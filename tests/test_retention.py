"""Opt-in expiry in a disposable workspace."""
from pathlib import Path
import sys, sqlite3, tempfile, unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT), str(ROOT/"ops")]
import retention, resources, cabinet, studio


class TrashTest(unittest.TestCase):
    def setUp(self):
        self.db=db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        resources.init(db)
        cabinet.index(db)
        temp=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(resources.ROOTS,local=Path(temp).resolve()))
        self.enterContext(patch.object(cabinet, "Store"))

    def test_independent_opt_in(self):
        db=self.db
        item=resources.upload(db, "demo.txt", b"sample")["id"]
        resources.handle(db,"trash",dict(ids=[item]))
        db.execute("UPDATE resource_files SET removed=1")
        cabinet.handle(db,"retention",dict(days="7"))
        retention.sweep(db,"resources")
        self.assertEqual(len(resources.listing(db)["items"]),1)
        for invalid in ("-1","", "1","7.0","never"):
            with self.assertRaises(studio.Issue):
                resources.handle(db,"retention",dict(days=invalid))
        resources.handle(db,"retention",dict(days="30"))
        resources.handle(db,"restore",dict(ids=[item]))
        retention.sweep(db,"resources")
        self.assertEqual(resources.content(db,item)[1],b"sample")
        resources.handle(db,"trash",dict(ids=[item]))
        retention.sweep(db,"resources")
        self.assertEqual(len(resources.listing(db)["items"]),1)
        db.execute("UPDATE resource_files SET removed=1")
        retention.sweep(db,"resources")
        self.assertEqual(resources.listing(db)["items"],[])
        self.assertFalse(any(p.is_file() for p in resources.ROOTS["local"].rglob("*")))
        self.assertEqual(cabinet.handle(db,"retention",{})["days"],7)

    def test_native_state_checked_before_delete(self):
        db=self.db
        store=cabinet.Store.return_value
        key="a"*32
        db.execute("INSERT INTO cabinet_labels VALUES(?,?,?,?,?,?,?,?)",(key,"Example","note","",1,2,0,1))
        db.commit()
        retention.sweep(db,"cabinet")
        store.call.assert_not_called()
        cabinet.handle(db,"retention",dict(days="7"))
        db.commit()
        for meta in ({"current_version":3},{"current_version":2,"versions":{"2":{"deletion_time":""}}}):
            store.call.return_value=meta
            retention.sweep(db,"cabinet")
            store.call.assert_called_once_with("metadata",key)
            store.call.reset_mock()
        store.call.side_effect=OSError()
        retention.sweep(db,"cabinet")
        self.assertTrue(cabinet.handle(db,"retention",{})["failed"])
        self.assertEqual(db.execute("SELECT count(*) FROM cabinet_labels").fetchone()[0],1)
        store.call.side_effect=None
        store.call.return_value={"current_version":2,"versions":{"2":{"deletion_time":"past"}}}
        retention.sweep(db,"cabinet")
        store.call.assert_called_with("metadata",key,method="DELETE")
        self.assertEqual(db.execute("SELECT count(*) FROM cabinet_labels").fetchone()[0],0)
        self.assertFalse(cabinet.handle(db,"retention",{})["failed"])
