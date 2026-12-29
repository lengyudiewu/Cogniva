"""Exercise resources using only temporary files and SQLite."""
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ops")]
import resources
import studio


class ResourcesTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        extra = root / "extra"
        extra.mkdir()
        self.volumes = {"local": root / "local", "extra": extra}
        self.enterContext(patch.object(resources, "ROOTS", self.volumes))
        self.db = sqlite3.connect(root / "space.db")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        with self.db:
            resources.init(self.db)

    def call(self, action, **data):
        with self.db:
            return resources.handle(self.db, action, data)

    def upload(self, name, data=b"first file", source="upload"):
        with self.db:
            return resources.upload(self.db, name, data, source)

    def file(self, id):
        return next(row for row in self.call("list")["items"] if row["id"] == id)

    def test_default_group_and_hierarchy(self):
        self.assertEqual(self.call("list")["groups"], [{"id": 0, "parent": 0, "name": ""}])
        child = self.call("group", name="child", parent=0)["id"]
        parent = self.call("group", name="parent", parent=0)["id"]
        nested = self.call("group", name="child", parent=parent)["id"]
        file = self.upload("sample.txt")["id"]
        self.call("move", ids=[file], group=parent)
        with self.assertRaisesRegex(studio.Issue, "api.resource_group_cycle"):
            self.call("group", id=parent, name="parent", parent=nested)
        self.call("delete-group", id=parent)
        groups = {row["id"]: row for row in self.call("list")["groups"]}
        self.assertEqual(groups[child]["name"], "child")
        self.assertEqual(groups[nested]["name"], "child (2)")
        self.assertEqual(groups[nested]["parent"], 0)
        self.assertEqual(self.file(file)["group"], 0)

    def test_rules_and_tags(self):
        artwork = self.call("group", name="Artwork", parent=0)["id"]
        selected = self.call("group", name="Selected", parent=0)["id"]
        first = self.call("rule", field="name", value="front", group=selected)["id"]
        self.call("rule", field="type", value="image", group=artwork)
        self.call("rule", field="source", value="avatar", group=selected)
        portrait = self.upload("Front.webp")["id"]
        second = self.upload("draft.jpG", b"draft", source="avatar")["id"]
        self.assertEqual(self.file(portrait)["group"], selected)
        self.assertEqual(self.file(second)["group"], artwork)
        self.call("rule", id=first, field="name", value="main", group=selected)
        self.call("classify", ids=[portrait])
        self.assertEqual(self.file(portrait)["group"], artwork)
        label = self.call("tag", name="新文件")["id"]
        self.call("tags", ids=[portrait, second], tags=[label])
        self.call("tag", id=label, name="入选")
        self.assertEqual(self.file(second)["tags"], [label])
        self.call("delete-tag", id=label)
        self.assertEqual(self.file(second)["tags"], [])

    def test_mixed_tags_are_one_change(self):
        first = self.upload("one.txt")["id"]
        second = self.upload("two.txt", b"another file")["id"]
        keep, old, new = [self.call("tag", name=k)["id"] for k in ("one", "old", "both")]
        self.call("tags", ids=[first], tags=[old, keep])
        self.call("tags", ids=[second], tags=[old])
        with self.db:
            self.db.execute(f"""CREATE TRIGGER interrupt BEFORE INSERT ON resource_file_tags
                WHEN NEW.file={second} BEGIN SELECT RAISE(ABORT,'interrupted'); END""")
        with self.assertRaises(studio.Issue):
            self.call("tags", ids=[first, second], tags=[new], keep=[keep])
        self.assertEqual(self.file(first)["tags"], [keep, old])
        self.assertEqual(self.file(second)["tags"], [old])
        self.db.execute("DROP TRIGGER interrupt")
        self.call("tags", ids=[first, second], tags=[new], keep=[keep])
        self.assertEqual(self.file(first)["tags"], [keep, new])
        self.assertEqual(self.file(second)["tags"], [new])

    def test_reference_and_recycle(self):
        portrait = self.upload("portrait.png")["id"]
        self.call("favorite", ids=[portrait], fav=True)
        self.call("rename", id=portrait, name="Profile pic")
        self.assertEqual(resources.content(self.db, portrait), ("Profile pic.png", b"first file"))
        self.assertTrue(self.file(portrait)["fav"])
        with self.db:
            resources.bind(self.db, "personal", portrait)
            resources.bind(self.db, "member:bot", portrait)
        with self.assertRaisesRegex(studio.Issue, "api.resource_in_use"):
            self.call("trash", ids=[portrait])
        with self.db:
            resources.bind(self.db, "personal", None)
            resources.bind(self.db, "member:bot", None)
        self.call("trash", ids=[portrait])
        self.assertTrue(self.file(portrait)["gone"])
        self.call("restore", ids=[portrait])
        self.assertFalse(self.file(portrait)["gone"])
        self.call("trash", ids=[portrait])
        self.call("purge", ids=[portrait])
        self.assertEqual(self.call("list")["items"], [])
        self.assertFalse(list(self.volumes["local"].glob("*/*")))

    def test_reuse_and_private_input(self):
        first = self.upload("notes.md")
        self.assertEqual(self.upload("version.txt"), {**first, "reused": True})
        self.assertNotEqual(first["id"], self.upload("notes.md", b"another version")["id"])
        for name in (".env", "private.key", "tls.crt", "id_ed25519"):
            with self.assertRaisesRegex(studio.Issue, "api.resource_private"):
                self.upload(name)
        with self.assertRaisesRegex(studio.Issue, "api.resource_private"):
            self.upload("example.txt", b"-----BEGIN PRIVATE KEY-----")
        with self.assertRaisesRegex(studio.Issue, "api.invalid"):
            self.upload("../example.txt")

    def test_storage_repeated_switches_and_rollback(self):
        first = self.upload("notes.md")["id"]
        trash = self.upload("discarded.md", b"second content")["id"]
        self.call("trash", ids=[trash])
        initial = next(self.volumes["local"].glob("*/*"))
        with patch.object(resources, "place", side_effect=OSError("mock unavailable")):
            with self.assertRaisesRegex(studio.Issue, "api.resource_storage"):
                self.call("storage", location="extra")
        self.assertTrue(initial.exists())
        self.assertEqual(self.call("list")["location"], "local")
        for dest, old in (("extra", "local"), ("local", "extra")):
            self.call("storage", location=dest)
            self.assertEqual(self.call("list")["location"], dest)
            self.assertEqual(resources.content(self.db, first)[1], b"first file")
            self.assertEqual(len(list(self.volumes[dest].glob("*/*"))), 2)
            self.assertFalse(list(self.volumes[old].glob("*/*")))
        self.call("restore", ids=[trash])
        self.assertEqual(resources.content(self.db, trash)[1], b"second content")

    def test_avatar_in_existing_transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        portrait = resources.upload(self.db, "avatar.png", b"sample", source="avatar")["id"]
        resources.bind(self.db, "personal", portrait)
        self.db.rollback()
        self.assertEqual(resources.references(self.db), {})
        self.assertEqual(self.call("list")["items"], [])


    def test_unmounted_extra_and_empty_local(self):
        self.volumes["extra"].rmdir()
        by_location = {v["id"]: v["free"] for v in self.call("list")["locations"]}
        self.assertIsInstance(by_location["local"], int)
        self.assertIsNone(by_location["extra"])
        with self.assertRaisesRegex(studio.Issue, "api.resource_storage"):
            self.call("storage", location="extra")
        self.assertEqual(self.call("list")["location"], "local")
        self.volumes["extra"].mkdir()
        self.call("storage", location="extra")
        self.call("storage", location="local")

    def test_cleanup_retries_failed_remove(self):
        document = self.upload("report.pdf")["id"]
        self.call("trash", ids=[document])
        with patch.object(Path, "unlink", side_effect=PermissionError):
            self.call("purge", ids=[document])
        self.assertEqual(self.call("list")["items"], [])
        self.assertTrue(list(self.volumes["local"].glob("*/*")))
        self.call("storage", location="local")
        self.assertFalse(list(self.volumes["local"].glob("*/*")))
