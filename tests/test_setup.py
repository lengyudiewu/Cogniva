"""Assistant setup regressions. No network or real model credentials."""
from pathlib import Path
import json
import sys
import sqlite3
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio

class SetupTests(unittest.TestCase):
    def setUp(self):
        db=self.db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("CREATE TABLE owner(zone TEXT,step TEXT);INSERT INTO owner VALUES('Asia/Shanghai','model');")
        studio.dbinit(db)
        self.cfg={"active":True,"rev":"abc","profile":{"name":"Example"},"model":{"provider":"Original"}}
        studio.save(db,self.cfg)
        for name in ("read","write","request_model","vault","gateway"):
            m=patch.object(studio,name)
            setattr(self,name,m.start())
            self.addCleanup(m.stop)
        self.call=lambda op,**kw:studio.handle(db,{"step":"model"},op,kw)
        self.read.return_value={"p":{"mode":"key","label":"Example"},"q":{"mode":"device","label":"OAuth"}}

    def test_skip_is_independent(self):
        self.assertTrue(studio.passed({"active":False}))
        self.gateway.assert_not_called()

    def test_switching_generation(self):
        self.read.return_value={"rev":"previous"}
        self.assertEqual(self.call("status")["live"],{})
        self.assertFalse(studio.passed(self.cfg))

    def test_device(self):
        self.request_model.return_value={"state":"pending"}
        self.call("device",provider="q")
        self.request_model.assert_called_once_with("device","q")
        with self.assertRaises(studio.Issue):self.call("device",provider="p")
        self.request_model.return_value={"ok":True}
        self.call("model",provider="q",model="demo")
        self.assertEqual(studio.config(self.db)["model"]["native"],"q")
        self.vault.assert_not_called()

    def test_rejected_key_keeps_original(self):
        self.request_model.return_value={"ok":False}
        with self.assertRaises(studio.Issue):self.call("model",provider="p",model="demo",key="fixture")
        self.assertEqual(studio.config(self.db),self.cfg)
        self.vault.assert_called_with(self.vault.call_args_list[0].args[0],erase=True)

    def test_native_credential_scope(self):
        self.request_model.return_value={"ok":True}
        self.call("model",provider="p",model="demo",key="fake-secret")
        current=studio.config(self.db)
        self.assertNotIn("fake-secret",json.dumps(current))
        self.assertNotIn("fake-secret",str(self.write.call_args))
        self.assertEqual(current["model"]["native"],"p")
        with self.assertRaises(studio.Issue):
            self.call("model",provider="自定义",model="demo",ref=current["model"]["ref"],url="https://example.org")

