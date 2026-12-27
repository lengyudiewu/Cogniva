"""Managed OpenViking index changes, no provider or server required."""
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch,Mock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import vector_api as api, vector_worker as worker, studio, viking


class IndexRoutes(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        (self.home/"requests").mkdir()
        self.status=self.home/"status.json"
        self.status.write_text(json.dumps(dict(route="local",stage="ready")))
        self.enterContext(patch.object(api,"HOME",self.home))
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.alias="cv-"+"f"*32
        self.cfg=dict(storage={},embedding=dict(dense=dict(api_base="http://indexer:8080/v1",model=worker.LOCAL)),
                      vlm=dict(api_key="relay",api_base="http://web:8080/internal/knowledge/v1"),server=dict(root_api_key="test"))

    def test_index_changes_leave_files_and_old_config_intact(self):
        initial=json.dumps(self.cfg)
        trial=worker.candidate(self.cfg,dict(route=self.alias,dim=384))
        self.assertEqual(json.dumps(self.cfg),initial)
        self.assertEqual(worker.route(trial),self.alias)
        self.assertEqual(trial["embedding"]["dense"]["api_key"],"relay")
        local=worker.candidate(trial,dict(route="local",dim=512))
        self.assertEqual(worker.route(local),"local")
        self.assertNotIn("api_key",local["embedding"]["dense"])
        self.assertNotEqual(trial["storage"],local["storage"])
        self.assertEqual(set(worker.ROLES),set(viking.READERS)|{"custodian"})
        for route in ("https://invalid.example/","../wrong","cv-123"):
            with self.assertRaises(ValueError):worker.candidate(self.cfg,dict(route=route,dim=1))

    def test_mismatch_never_rebuilds_or_publishes(self):
        with patch.object(worker,"maintenance"),patch.object(worker,"inventory",return_value={}),\
             patch.object(worker,"build_opener") as opener,patch.object(worker,"write") as write,\
             patch.object(worker,"rebuild") as rebuild:
            opener.return_value.open.return_value=io.BytesIO(b'{"data":[{"embedding":[1]}]}')
            with self.assertRaises(ValueError):
                worker.change(self.cfg,dict(route=self.alias,dim=256),Mock())
            rebuild.assert_not_called()
            write.assert_not_called()

    def test_consent_then_queue_once(self):
        args=dict(action="change",pick="saved")
        binding=dict(cabinet="saved",url="https://invalid.example",id="example")
        with patch.object(api.cabinet,"model_binding",return_value=(binding,"demo")) as read,\
                patch.object(api,"embed",return_value=({},128)) as probe:
            with self.assertRaises(studio.Issue):api.select(self.db,args)
            read.assert_not_called()
            args.update(allow="1")
            self.assertEqual(api.select(self.db,args)["stage"],"queued")
            with self.assertRaises(studio.Issue):api.select(self.db,args)
            probe.assert_called_once()
        job=json.loads((self.home/"requests/job.json").read_bytes())
        self.assertEqual(set(job),{"id","route","dim"})
        self.assertEqual(api.route(self.db,job["route"]),(binding,128))

    def test_relay_rejects_unselected_and_changed_destinations(self):
        api.schema(self.db)
        binding=dict(cabinet="example",url="https://invalid.example",id="x")
        self.db.execute("INSERT INTO embedding_routes VALUES(?,?,?)",(self.alias,json.dumps(binding),1))
        def relay():
            b=json.dumps(dict(input="sample",model=self.alias)).encode()
            status=[]
            api.relay({"REQUEST_METHOD":"POST","HTTP_AUTHORIZATION":"Bearer internal",
                       "CONTENT_LENGTH":len(b),"wsgi.input":io.BytesIO(b)},lambda code,h:status.append(code),lambda:self.db)
            return status[0].split()[0]
        with patch.object(api.locker,"vault",return_value="internal"),patch.object(api,"embed") as probe,\
             patch.object(api.cabinet,"model_binding",return_value=({**binding,"id":"changed"},"test")) as read:
            self.assertEqual(relay(),"403")
            read.assert_not_called()
            self.status.write_text(json.dumps(dict(stage="index",route="local",target=self.alias)))
            self.assertEqual(relay(),"403")
            probe.assert_not_called()
            read.return_value=binding,"test"
            probe.return_value={},1
            self.assertEqual(relay(),"200")
            self.status.write_text(json.dumps(dict(stage="failed",route="local",target=self.alias)))
            self.assertEqual(relay(),"403")
            probe.assert_called_once()

    def test_invalid_vectors(self):
        for values in [[True],[0],[1,1],[float("inf")],["1"]]:
            with patch.object(api,"build_opener") as opener:
                opener.return_value.open.return_value=io.BytesIO(json.dumps(dict(data=[dict(embedding=values)])).encode())
                with self.assertRaises(studio.Issue):api.embed("https://invalid.example","m","demo","x",1)

    def test_recovery_uses_committed_route_and_survives_repeated_restart(self):
        for old,outcome in (("prepare","interrupted"),("index","interrupted"),
                            ("verify","interrupted"),("starting","done"),("failed","failed")):
            info=dict(id="ticket",stage=old,target=self.alias,route="local")
            state=worker.startup(info,"local")
            self.assertEqual(state,dict(stage="starting",result=outcome,route="local",id="ticket"))
            self.assertEqual(worker.startup(state,"local"),state)
        committed=worker.startup(dict(id="ticket",stage="verify",target=self.alias),self.alias)
        self.assertEqual(committed["result"],"done")
        self.assertEqual(committed["route"],self.alias)
        self.assertNotIn("target",committed)

    def test_failure_waits_for_previous_service_and_drops_target_authorization(self):
        cfg=self.home/"ov.conf"
        cfg.write_text(json.dumps(self.cfg))
        job=dict(id="b"*32,route=self.alias,dim=256)
        (self.home/"requests/job.json").write_text(json.dumps(job))
        proc=Mock()
        proc.poll.return_value=None
        reads=[]
        def ready(p,port):
            saved=json.loads(self.status.read_text())
            reads.append(saved)
            self.assertEqual(saved["stage"],"starting")
            self.assertNotIn("target",saved)
            self.assertEqual(port,1933)
            self.assertEqual(saved["route"],"local")
        with patch.object(worker,"HOME",cfg),patch.object(worker,"JOBS",self.home),\
             patch.object(worker.os,"chown",create=True),patch.object(worker.signal,"signal"),\
             patch.object(worker,"start",return_value=proc),patch.object(worker,"stop"),\
             patch.object(worker,"wait_ready",side_effect=ready),\
             patch.object(worker,"write",side_effect=lambda p,o:p.write_text(json.dumps(o))),\
             patch.object(worker.time,"sleep",side_effect=[None,SystemExit]),\
             patch.object(worker,"change",side_effect=ValueError) as change:
            with self.assertRaises(SystemExit):worker.run()
        self.assertEqual([r["result"] for r in reads],["ready","failed"])
        self.assertEqual(json.loads(self.status.read_text())["stage"],"failed")
        change.assert_called_once()
