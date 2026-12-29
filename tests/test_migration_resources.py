from io import BytesIO
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ops")]
import migration_local
import migration_resources as transfer
import resources
import studio


class Transfer(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.database("source")
        self.target = self.database("target")
        self.avatar = "data:image/png;base64,YQ=="
        self.configs = {self.source: {"profile": {"avatar": self.avatar}}, self.target: {}}
        self.enterContext(patch.object(studio, "config", self.configs.__getitem__))
        self.source_dir = {"local": self.root / "source-files"}
        self.extra = self.root / "extra"
        self.extra.mkdir()
        self.target_dir = {"local": self.root / "target-files", "extra": self.extra}

    def database(self, name):
        db = sqlite3.connect(self.root / name)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        with db:
            resources.init(db)
        return db

    def run_import(self, data, apply, settings=False):
        result = migration_local.Result(apply)
        with self.target, patch.object(resources, "ROOTS", self.target_dir), ZipFile(data) as z:
            transfer.restore(self.target, z, result, settings=settings)
        return result

    def seed(self, extras=()):
        db = self.source
        data = BytesIO()
        with db, patch.object(resources, "ROOTS", self.source_dir), ZipFile(data,"w") as z:
            parent = resources.handle(db,"group",{"name":"parent"})["id"]
            nested = resources.handle(db,"group",{"name":"nested","parent":parent})["id"]
            resources.handle(db,"group",{"name":"empty"})
            label = resources.handle(db,"tag",{"name":"label"})["id"]
            resources.handle(db,"rule",{"field":"name","value":"abc","group":nested})
            id = resources.upload(db,"abc.png",b"avatar test")["id"]
            resources.bind(db,"personal",id)
            resources.bind(db,"member:x",id)
            resources.handle(db,"tags",{"ids":[id],"tags":[label]})
            resources.handle(db,"favorite",{"ids":[id],"fav":True})
            junk = resources.upload(db,"old.txt",b"old test")["id"]
            resources.handle(db,"trash",{"ids":[junk]})
            for name,raw in extras:
                resources.upload(db,name,raw)
            self.assertEqual(transfer.export(transfer.snapshot(db),z),2+len(extras))
            z.writestr("workspace/preferences.json",json.dumps(self.configs[db]))
        return data

    def test_remap_target_storage_and_repeat(self):
        data = self.seed()
        with self.target, patch.object(resources,"ROOTS",self.target_dir):
            resources.handle(self.target,"group",{"name":"already there"})
            resources.handle(self.target,"tag",{"name":"already there"})
            resources.handle(self.target,"storage",{"location":"extra"})
            resources.upload(self.target,"local.txt",b"local")
        before = self.target.total_changes
        first = self.run_import(data,False,settings=True)
        self.assertEqual(self.target.total_changes,before)
        self.assertEqual(len(list(self.extra.glob("*/*"))),1)
        self.configs[self.target] = {"profile":{"avatar":self.avatar}}
        result = self.run_import(data,True,settings=True)
        self.assertEqual(result["added"],first["added"])
        self.assertEqual(len(list(self.extra.glob("*/*"))),3)
        repeat = self.run_import(data,True,settings=True)
        self.assertEqual((repeat["added"],repeat["conflicts"]),(0,0))
        with patch.object(resources,"ROOTS",self.target_dir):
            info = resources.listing(self.target)
        lookup = {r["name"]:r for r in info["items"]}
        groups = {r["name"]:r for r in info["groups"]}
        self.assertIn("empty",groups)
        self.assertEqual(lookup["abc.png"]["group"],groups["nested"]["id"])
        self.assertEqual(groups["nested"]["parent"],groups["parent"]["id"])
        self.assertEqual(lookup["abc.png"]["tags"],[next(t["id"] for t in info["tags"] if t["name"]=="label")])
        self.assertTrue(lookup["abc.png"]["fav"])
        self.assertTrue(lookup["old.txt"]["gone"])
        self.assertEqual(lookup["abc.png"]["refs"],["personal"])


    def test_preserve_target_metadata_and_no_settings_reference(self):
        data = self.seed()
        with self.target, patch.object(resources,"ROOTS",self.target_dir):
            existing = resources.upload(self.target,"preferred.png",b"avatar test")["id"]
        self.configs[self.target] = {"profile":{"avatar":self.avatar}}
        receipt = self.run_import(data,True)
        self.assertTrue(receipt["conflicts"])
        with patch.object(resources,"ROOTS",self.target_dir):
            self.assertEqual(resources.content(self.target,existing)[0],"preferred.png")
        self.assertEqual(resources.references(self.target),{})

    def test_interrupted_restore_only_discards_its_own_new_files(self):
        data = self.seed((("new.txt",b"new data"),("interrupted.txt",b"last data")))
        with patch.object(resources,"ROOTS",self.target_dir):
            with self.target:
                original = resources.upload(self.target,"preferred.png",b"avatar test")["id"]
            repaired = resources.object_path("local",sha256(b"avatar test").hexdigest())
            repaired.unlink()
            digest = sha256(b"old test").hexdigest()
            preexisting = resources.object_path("local",digest)
            resources.place(preexisting,digest,lambda stream:stream.write(b"old test"))
            new = resources.object_path("local",sha256(b"new data").hexdigest())
            interrupted = resources.object_path("local",sha256(b"last data").hexdigest())

        place = resources.place
        def fail_last(path,digest,write):
            if path==interrupted:raise OSError("copy failed")
            return place(path,digest,write)

        with patch.object(resources,"place",side_effect=fail_last),self.assertRaisesRegex(studio.Issue,"api.resource_storage"):
            self.run_import(data,True)
        self.assertEqual(repaired.read_bytes(),b"avatar test")
        self.assertEqual(preexisting.read_bytes(),b"old test")
        self.assertFalse(new.exists())
        self.assertFalse(interrupted.exists())
        self.assertEqual([row[0] for row in self.target.execute("SELECT id FROM resource_files")],[original])

        result = self.run_import(data,True)
        self.assertEqual(result["resourceFiles"],3)
        self.assertEqual(new.read_bytes(),b"new data")
        self.assertEqual(interrupted.read_bytes(),b"last data")

    def test_reject_missing_or_corrupt_blob(self):
        original = self.seed()
        for omit in (True,False):
            invalid = BytesIO()
            with ZipFile(original) as src, ZipFile(invalid,"w") as dest:
                for name in src.namelist():
                    raw = src.read(name)
                    if name.startswith(transfer.FILES):
                        if omit:
                            continue
                        raw = b"x"*len(raw)
                    dest.writestr(name,raw)
            for apply in (False,True):
                before = self.target.total_changes
                with self.assertRaisesRegex(studio.Issue,"api.backup_corrupt"):
                    self.run_import(invalid,apply)
                self.assertEqual(self.target.total_changes,before)

    def test_conflicting_avatar_cannot_take_source_link(self):
        data = self.seed()
        self.configs[self.target] = {"profile":{"avatar":"data:image/png;base64,Yg=="}}
        result = self.run_import(data,True,settings=True)
        self.assertEqual(resources.references(self.target),{})
        self.assertGreater(result["conflicts"],0)
