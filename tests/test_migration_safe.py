"""Offline exercise of the real cabinet API, intercepting only locker I/O."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from copy import deepcopy
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ops")]
import app, cabinet, locker, migration_safe as safe, studio


class Transfer(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "safe.bin"
        self.enterContext(patch.object(app, "STATE", self.path.parent))
        self.password = secrets.token_urlsafe()
        self.items = {}
        self.reads = []
        self.enterContext(patch.object(locker, "call", self.bao))
        self.enterContext(patch.object(locker, "read", lambda name: {"fixture": name}))
        self.enterContext(patch.object(locker, "vault", side_effect=AssertionError("system vault")))

    def bao(self, path, data=None, token=None, method=None):
        if path == "auth/approle/login":
            self.assertEqual(data, {"fixture": "studio.json"})
            return {"auth": {"client_token": "fixture"}}
        self.assertEqual(token, "fixture")
        self.assertRegex(path, "^cabinet/data/items/[a-f0-9]{32}$")
        key = path.split("/")[-1]
        if data is None:
            self.reads.append(key)
            if key not in self.items:
                raise HTTPError(path, 404, "missing", {}, None)
            return {"data": deepcopy(self.items[key])}
        version = self.items.get(key, {}).get("metadata", {}).get("version", 0)
        if data["options"] != {"cas": version}:
            raise HTTPError(path, 400, "check-and-set failed", {}, None)
        meta = {"version": version + 1}
        self.items[key] = dict(data=deepcopy(data["data"]), metadata=meta)
        return {"data": meta}

    def create(self, name, kind="note", **values):
        return cabinet.handle(self.db, "save", dict(name=name, kind=kind, values=json.dumps(values)))["id"]

    def empty(self):
        self.items = {}
        self.db.close()
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.reads.clear()

    def decrypt(self):
        raw = self.path.read_bytes()
        self.assertNotIn(self.password.encode(), raw)
        self.assertNotIn(b"fixture-note", raw)
        self.assertNotIn(b"PublicLabel", raw)
        self.cipher = safe._cipher(self.password, raw[:16])
        return json.loads(self.cipher.decrypt(urlsafe_b64encode(raw[16:])))

    def test_native_roundtrip(self):
        key = self.create("PublicLabel", "api", auth="bearer", endpoint="https://example.invalid",
                          model="test", secret="fixture-note")
        cabinet.handle(self.db, "grant", dict(id=key, version=1, codex="1"))
        trashed = self.create("Trash", note="removed")
        self.db.execute("UPDATE cabinet_labels SET removed=1 WHERE id=?", (trashed,))
        self.create("Login", "login", username="fixture", password="fixture")
        self.create("Consent", "oauth", client="fixture", secret="fixture")
        self.create("Session", "api", auth="cookie", cookie="fixture")
        self.db.execute("CREATE TABLE owner(dummy)")
        self.db.execute("INSERT INTO owner VALUES('do-not-export')")
        self.reads.clear()
        result = safe.export(self.db, self.path, self.password)
        self.assertEqual(result, dict(added=1, skipped=0, conflicts=0, items=[], warnings=[]))
        self.assertNotIn(trashed, self.reads)
        data = self.decrypt()
        self.assertEqual(data["items"], [{k: self.items[key]["data"][k] for k in safe.FIELDS}])
        self.assertNotIn("do-not-export", json.dumps(data))
        self.empty()
        self.db.execute("PRAGMA query_only=1")
        self.assertEqual(safe.run(self.db, self.path, self.password), result)
        self.assertEqual(self.items, {})
        self.db.execute("PRAGMA query_only=0")
        self.assertEqual(safe.run(self.db, self.path, self.password, apply=True), result)
        self.db.commit()
        new, = self.items
        self.assertNotEqual(new, key)
        self.assertEqual(self.items[new]["metadata"]["version"], 1)
        self.assertEqual(self.items[new]["data"]["grants"], [])
        self.assertEqual(self.db.execute("SELECT * FROM cabinet_grants").fetchall(), [])
        self.assertEqual(cabinet.reveal(dict(id=new, version=1, field="secret")), {"value": "fixture-note"})
        self.assertEqual(safe.run(self.db, self.path, self.password, apply=True),
                         dict(result, added=0, skipped=1))
        self.assertEqual(list(self.items), [new])

    def test_conflicts_and_duplicates(self):
        for x in range(23):
            self.create(f"标签{x}", note="source")
        self.create("same", note="identical")
        self.create("same", note="identical")
        self.create("new", note="fresh")
        safe.export(self.db, self.path, self.password)
        self.empty()
        for x in range(23):
            self.create(f"标签{x}", note="target")
        self.create("same", note="identical")
        self.db.execute("UPDATE cabinet_labels SET removed=1 WHERE name='标签0'")
        self.db.commit()
        old = deepcopy(self.items)
        preview = safe.run(self.db, self.path, self.password)
        self.assertEqual(old, self.items)
        self.assertEqual((preview["added"], preview["skipped"], preview["conflicts"]), (1, 2, 23))
        self.assertEqual(len(preview["items"]), 20)
        self.assertTrue(all(x.startswith("标签") for x in preview["items"]))
        self.assertEqual(safe.run(self.db, self.path, self.password, apply=True), preview)
        self.assertEqual(len(self.items), len(old)+1)
        self.assertTrue(all(self.items[k] == value for k, value in old.items()))
        again = safe.run(self.db, self.path, self.password, apply=True)
        self.assertEqual(again, dict(preview, added=0, skipped=3))

    def test_auth_and_full_validation_before_writing(self):
        self.create("first", note="fixture-note")
        self.create("second", note="fixture-note")
        safe.export(self.db, self.path, self.password)
        original = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            safe.export(self.db, self.path, self.password)
        self.assertEqual(original, self.path.read_bytes())
        data = self.decrypt()
        self.empty()
        with self.assertRaisesRegex(studio.Issue, "api.backup_corrupt"):
            safe.run(self.db, self.path, secrets.token_urlsafe(), apply=True)
        for raw in [original[:-1], original+b"x", bytes([original[0]^1])+original[1:],
                    original[:60]+bytes([original[60]^1])+original[61:], b"plain"]:
            self.path.write_bytes(raw)
            with self.assertRaisesRegex(studio.Issue, "api.backup_corrupt"):
                safe.run(self.db, self.path, self.password, apply=True)
        for extra in (dict(grants=["codex"]), dict(id="0"*32), dict(kind="login"),
                      dict(values={"note": "demo", "unknown": "bad"}), dict(expires="invalid")):
            forged = deepcopy(data)
            forged["items"][-1].update(extra)
            self.path.write_bytes(original[:16]+urlsafe_b64decode(self.cipher.encrypt(json.dumps(forged).encode())))
            with self.assertRaises(studio.Issue):
                safe.run(self.db, self.path, self.password, apply=True)
        self.assertEqual(self.items, {})
        self.assertEqual(self.db.execute("SELECT * FROM sqlite_master").fetchall(), [])

    def test_empty_and_changed(self):
        with self.assertRaises(studio.Issue):
            safe.export(self.db, self.path, "")
        self.assertFalse(self.path.exists())
        with self.assertRaisesRegex(studio.Issue, "api.migration_safe_empty"):
            safe.export(self.db, self.path, self.password)
        self.assertFalse(self.path.exists())
        self.create("Login", "login", username="fixture", password="fixture")
        self.create("Session", "api", auth="cookie", cookie="fixture")
        with self.assertRaisesRegex(studio.Issue, "api.migration_safe_empty"):
            safe.export(self.db, self.path, self.password)
        self.assertFalse(self.path.exists())
        key = self.create("changed", note="fixture-note")
        self.items[key]["metadata"]["version"] = 2
        with self.assertRaisesRegex(studio.Issue, "api.backup_changed"):
            safe.export(self.db, self.path.with_suffix(".new"), self.password)
        self.assertFalse(self.path.with_suffix(".new").exists())

    def test_safe_limits(self):
        import migration
        with patch.dict(migration.uploads, {}), patch.object(migration, "schedule_cleanup"):
            with self.assertRaisesRegex(studio.Issue, "api.migration_safe_size"):
                migration.begin(self.path.parent, "sid", dict(kind="safe", size=safe.LIMIT + 1))
            self.assertFalse(migration.uploads)
        self.create("a", note="fixture")
        safe.export(self.db, self.path, self.password)
        with self.assertRaisesRegex(studio.Issue, "api.backup_corrupt"):
            safe.run(self.db, self.path, "short")

    def test_lost_receipt_at_apply_boundary(self):
        import migration
        self.create("first", note="fixture")
        self.create("second", note="fixture")
        safe.export(self.db, self.path, self.password)
        self.empty()
        item=dict(id="item",size=self.path.stat().st_size,path=self.path,kind="safe")
        self.enterContext(patch.dict(migration.uploads, {"sid":item}))
        data=dict(id=item["id"],passphrase=self.password)
        def handle(action):return migration.handle(self.db,self.path.parent,"sid",action,data,{})
        data["proof"]=handle("preview")["proof"]
        put=cabinet.Store.put
        def lose_second(store,key,body,version):
            result=put(store,key,body,version)
            if len(self.items)==2:raise TimeoutError("lost ack")
            return result
        with patch.object(cabinet.Store, "put", lose_second), self.assertRaisesRegex(studio.Issue, "api.migration_partial"):
            handle("apply")
        self.assertTrue(handle("status")["partial"])
        self.assertEqual(len(self.items),2)
        with self.assertRaisesRegex(studio.Issue, "api.migration_stale"):handle("apply")
        data["proof"]=handle("preview")["proof"]
        handle("apply")
        self.assertEqual(len(self.items),2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM cabinet_labels").fetchone()[0],2)
        self.assertTrue(all(item["metadata"]["version"]==1 for item in self.items.values()))

    def test_apply_serializes_with_regular_mutations(self):
        import threading
        self.create("a", note="fixture")
        safe.export(self.db, self.path, self.password)
        self.empty()
        lock=threading.Lock()
        put=cabinet.Store.put
        def checked(store,key,body,version):
            self.assertTrue(lock.locked())
            return put(store,key,body,version)
        with patch.object(cabinet, "MUTATIONS", lock, create=True), patch.object(cabinet.Store,"put",checked):
            safe.run(self.db,self.path,self.password,apply=True)
        self.assertFalse(lock.locked())

    def test_retry_after_partial_kv_failure(self):
        for name in ["a", "b", "c"]:
            self.create(name, note="fixture-note")
        safe.export(self.db, self.path, self.password)
        self.empty()
        put = cabinet.Store.put

        def interrupted(store, key, body, expected):
            if self.items:
                raise OSError("simulated outage")
            return put(store, key, body, expected)

        with self.assertRaises(OSError), patch.object(cabinet.Store, "put", interrupted), app.connect() as db:
            cabinet.index(db)
            db.execute("DELETE FROM cabinet_grants")
            self.assertTrue(db.in_transaction)
            safe.run(db, self.path, self.password, apply=True)
        self.assertEqual(len(self.items), 1)
        with app.connect() as db:
            self.assertEqual(db.execute("SELECT id FROM cabinet_labels").fetchone()[0], next(iter(self.items)))
            result = safe.run(db, self.path, self.password, apply=True)
            self.assertEqual((result["added"], result["skipped"], len(self.items)), (2, 1, 3))
            self.assertFalse(db.in_transaction)

    def test_retry_when_kv_ack_lost(self):
        self.create("lost", note="fixture-note")
        safe.export(self.db, self.path, self.password)
        self.empty()
        put = cabinet.Store.put

        def lost(store, key, body, expected):
            put(store, key, body, expected)
            raise TimeoutError("lost response")

        with self.assertRaises(TimeoutError), patch.object(cabinet.Store, "put", lost), app.connect() as db:
            safe.run(db, self.path, self.password, apply=True)
        key, = self.items
        self.reads.clear()
        with app.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM cabinet_labels").fetchone()[0], 0)
            result = safe.run(db, self.path, self.password, apply=True)
            self.assertEqual((len(self.items), self.items[key]["metadata"]["version"]), (1, 1))
            self.assertEqual(self.reads, [key])
            self.assertEqual(result["added"], 1)
            self.assertEqual(db.execute("SELECT id FROM cabinet_labels").fetchone()[0], key)
        with app.connect() as db:
            self.assertEqual(safe.run(db, self.path, self.password, apply=True)["skipped"], 1)
        self.empty()
        safe.run(self.db, self.path, self.password, apply=True)
        self.assertNotIn(key, self.items)

    def test_unindexed_record_changed_since_failure(self):
        self.create("changed", note="fixture-note")
        safe.export(self.db, self.path, self.password)
        self.empty()
        with self.assertRaises(sqlite3.OperationalError), app.connect() as db:
            with patch.object(cabinet, "sync", side_effect=sqlite3.OperationalError("fixture")):
                safe.run(db, self.path, self.password, apply=True)
        key, = self.items
        self.items[key]["data"]["values"]["note"] = "different"
        before = deepcopy(self.items)
        with app.connect() as db:
            result = safe.run(db, self.path, self.password, apply=True)
            self.assertEqual(result, dict(added=0, skipped=0, conflicts=1, items=["changed"], warnings=[]))
            self.assertEqual(db.execute("SELECT count(*) FROM cabinet_labels").fetchone()[0], 0)
            self.assertEqual(self.items, before)


if __name__ == "__main__":
    unittest.main()
