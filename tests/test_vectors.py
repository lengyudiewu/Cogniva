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
            with self.assertRaises(studio.Issue):api.select(self.db,args)
            args["revision"]=api.revision(binding)
            self.assertEqual(api.select(self.db,args)["stage"],"queued")
            with self.assertRaises(studio.Issue):api.select(self.db,args)
            probe.assert_called_once()
        job=json.loads((self.home/"requests/job.json").read_bytes())
        self.assertEqual(set(job),{"id","route","dim"})
        self.assertEqual(api.route(self.db,job["route"]),(binding,128))

    def test_old_consent_never_tests_a_replaced_endpoint(self):
        saved=dict(cabinet="saved",url="https://a.example",id="model",provider="label")
        with patch.object(api.cabinet,"available_models",return_value={"kv-saved":saved}):
            item,=api.select(self.db,dict(action="options"))["models"]
        self.assertEqual(item["endpoint"],saved["url"])
        self.assertIsInstance(item["revision"],str)
        args=dict(action="change",pick="saved",allow="1",revision=item["revision"])
        for change in (dict(url="https://b.example"),dict(id="different")):
            with patch.object(api.cabinet,"model_binding",return_value=({**saved,**change},"fake")), \
                    patch.object(api,"embed",return_value=({},128)) as probe:
                with self.assertRaises(studio.Issue):api.select(self.db,args)
                probe.assert_not_called()
        self.assertFalse((self.home/"requests/job.json").exists())

    def test_revocation_survives_historical_success_and_can_recover(self):
        api.schema(self.db)
        item=dict(cabinet="saved",url="https://a.example",id="model",provider="label")
        self.db.execute("INSERT INTO embedding_routes VALUES(?,?,?)",(self.alias,json.dumps(item),1))
        self.status.write_text(json.dumps(dict(route=self.alias,stage="done")))
        with patch.object(api.cabinet,"model_binding",side_effect=studio.Issue("api.object_denied")):
            self.assertFalse(api.status(self.db)["available"])
        with patch.object(api.cabinet,"model_binding",return_value=({**item,"provider":"renamed"},"fake")):
            self.assertTrue(api.status(self.db)["available"])

    def test_extraction_is_not_disabled_by_vector_probe(self):
        item=dict(cabinet="saved",url="https://a.example",id="model",provider="label")
        studio.dbinit(self.db)
        self.db.execute("UPDATE studio SET config=? WHERE id=1",(json.dumps({"knowledge":item}),))
        with patch.object(api.cabinet,"available_models",return_value={"kv-saved":item}), \
             patch.object(api.cabinet,"model_binding",return_value=(item,"fake")), \
             patch.object(api,"embed",return_value=({},128)) as probe:
            self.assertEqual([],api.select(self.db,dict(action="options"))["models"])
            with self.assertRaises(studio.Issue):
                api.select(self.db,dict(action="change",allow="1",pick="saved",revision=api.revision(item)))
            probe.assert_not_called()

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

    def test_new_service_one_write_and_rotation_during_probe(self):
        item=dict(cabinet="saved",url="https://a.example",id="model",provider="label",version=3)
        args=dict(action="change",pick="saved",allow="1",revision=api.revision(item))
        with patch.object(api.cabinet,"model_binding",side_effect=[(item,"test"),(dict(item,version=4),"test")]),              patch.object(api,"embed",return_value=({},128)):
            with self.assertRaises(studio.Issue):api.select(self.db,args)
        self.assertFalse((self.home/"requests/job.json").exists())
        with patch.object(api.cabinet,"model_binding",return_value=(item,"test")),              patch.object(api.cabinet,"create_embedding",return_value={"id":"saved","version":3}) as create,              patch.object(api,"embed",return_value=({},128)):
            state=api.select(self.db,dict(action="change",pick="new",allow="1",
                                          endpoint=item["url"],model=item["id"],secret="test"))
            self.assertEqual(state["stage"],"queued")
            create.assert_called_once()

    def test_inventory_reaches_deep_untagged_experiences_and_skips_sessions(self):
        base="viking://user/owner"
        path=base+"/memories/experiences/deep/more/tip.md"
        def page(op,uri,**kw):
            self.assertEqual(op,"fs/ls")
            self.assertEqual(kw["recursive"],"false")
            suffix=path[len(uri)+1:].split("/")[0]
            target=uri+"/"+suffix
            items=[dict(uri=target,isDir=target!=path,size=3)]
            if uri==base:items.append(dict(uri=base+"/sessions",isDir=True))
            return dict(result=items)
        with patch.object(worker,"member",return_value=page):
            before=worker.inventory(0,"test",["owner"])
        self.assertIn(path,before["owner"])
        self.assertNotIn(base+"/sessions",before["owner"])
        with patch.object(worker,"inventory",return_value=before),patch.object(worker,"member") as client:
            client.return_value.return_value={"result":{"resources":[],"memories":[dict(uri=path,access="denied")]}}
            with self.assertRaises(ValueError):worker.check(0,"test",before)
            client.return_value.return_value={"result":{"resources":[],"memories":[dict(uri=path)]}}
            worker.check(0,"test",before)

    def test_first_public_start_failure_returns_to_original_index_once(self):
        cfg=self.home/"ov.conf"
        cfg.write_text(json.dumps(self.cfg))
        job=dict(id="c"*32,route=self.alias,dim=256)
        (self.home/"requests/job.json").write_text(json.dumps(job))
        proc=Mock()
        proc.poll.return_value=None
        attempts=[]
        def ready(p,port):
            attempts.append(worker.route(json.loads(cfg.read_bytes())))
            if len(attempts)==2:raise TimeoutError()
        def publish(old,job,progress):cfg.write_text(json.dumps(worker.candidate(old,job)))
        with patch.object(worker,"HOME",cfg),patch.object(worker,"JOBS",self.home),              patch.object(worker.os,"chown",create=True),patch.object(worker.signal,"signal"),              patch.object(worker,"start",return_value=proc),patch.object(worker,"stop"),              patch.object(worker,"wait_ready",side_effect=ready),              patch.object(worker,"write",side_effect=lambda p,o:p.write_text(json.dumps(o))),              patch.object(worker.time,"sleep",side_effect=[None,None,SystemExit]),              patch.object(worker,"change",side_effect=publish) as change:
            with self.assertRaises(SystemExit):worker.run()
        self.assertEqual(attempts,["local",self.alias,"local"])
        self.assertEqual(json.loads(self.status.read_bytes())["stage"],"failed")
        self.assertEqual(json.loads(cfg.read_bytes()),self.cfg)
        change.assert_called_once()

    def test_estimate_marks_truncated_depth_and_counts_other_identities(self):
        def listing(root,**kw):
            return dict(result=[dict(uri=root+"/sample.md",isDir=False),
                                dict(uri=root+"/branch/deep/folder",isDir=True)])
        with patch.object(api.viking,"Client") as client:
            client.return_value.ls.side_effect=listing
            result=api.estimate()
        self.assertEqual(result,dict(count=len(viking.READERS)+2,more=True))

    def test_estimate_does_not_stop_at_first_page(self):
        def listing(root,**kw):
            return dict(result=[dict(uri=root+"/ok.md",isDir=False),
                                dict(uri=root+"/denied.md",isDir=False,access="denied")],
                        has_more=root=="viking://user/owner")
        with patch.object(api.viking,"Client") as client:
            client.return_value.ls.side_effect=listing
            self.assertEqual(api.estimate(),dict(count=len(viking.READERS)+2,more=True))
