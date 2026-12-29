"""Desktop handshake, directory filtering and delivery, without a live Codex login."""
import hashlib
import secrets
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ops"))
import desktop
import archive
import knowledge


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        desktop.init(self.db)
        self.token = secrets.token_hex(32)
        self.info = {"machine": "desktop", "roots": ["project"]}
        self.request = self.poll(join=True)

    def poll(self, **fields):
        with self.db:
            return desktop.poll(self.db, self.info | fields, self.token)

    def action(self, name, **fields):
        with self.db:
            return desktop.handle(self.db, name, fields)

    def test_model_choice_is_validated_and_sent(self):
        from unittest.mock import patch
        self.action("approve", **self.request)
        self.poll(models=["model-a","model-b"])
        with self.assertRaises(desktop.Problem):
            self.action("send",root="project",prompt="test",model="unknown")
        with patch.object(desktop,"vault",return_value={"company":"c","agent":"a"}), patch.object(desktop,"pc",return_value={"companyId":"c","assigneeAgentId":"a","createdByAgentId":"a","id":"issue","identifier":"T-1"}):
            self.action("send",root="project",prompt="test",model="model-b")
            self.db.execute("UPDATE jobs SET state='queued' WHERE state='assigning'")
            self.db.commit()
            self.assertEqual(self.poll()["job"]["model"], "model-b")
        self.assertEqual(self.action("status")["tasks"][0]["model"],"model-b")

    def test_native_options_and_pins(self):
        from unittest.mock import patch
        self.action("approve", **self.request)
        self.poll(models=[dict(name="alpha",efforts=["low","medium"],tiers=["priority"],default=True)],
                  threads=[dict(id="t",root="project",name="A",updated=1,status="idle",pinned=True,model="alpha",effort="medium")])
        d=self.action("status")["device"]
        self.assertTrue(d["threads"][0]["pinned"])
        self.assertEqual(d["choices"][0]["efforts"],["low","medium"])
        for invalid in ({"effort":"high"},{"speed":"ultrafast"}):
            with self.assertRaises(desktop.Problem):
                self.action("send",root="project",thread="t",prompt="test",**invalid)
        with patch.object(desktop,"vault",return_value={"company":"c","agent":"a"}), patch.object(desktop,"pc",return_value={"companyId":"c","assigneeAgentId":"a","createdByAgentId":"a","id":"issue","identifier":"T-2"}):
            self.action("send",root="project",thread="t",prompt="test",speed="default",effort="low")
            self.db.execute("UPDATE jobs SET state='queued' WHERE state='assigning'")
            self.db.commit()
            job=self.poll()["job"]
            self.assertEqual((job["thread"],job["speed"],job["effort"]),("t","default","low"))

    def test_private_pairing_and_revoke(self):
        self.assertNotIn("request", desktop.snapshot(self.db, False))
        with self.assertRaises(desktop.Problem), self.db:
            desktop.handle(self.db, "approve", self.request, "hermes")
        with self.assertRaises(desktop.Problem):
            self.action("approve", code="wrong")
        self.assertIsNone(desktop.device(self.db))
        self.action("approve", **self.request)
        self.assertTrue(self.poll()["online"])
        self.action("forget",code=self.request["code"])
        self.assertTrue(self.poll()["unbound"])

    def test_single_project_memory_needs_neither_team_nor_write_access(self):
        self.info.update(memoryVersion=1,readOnly=True,team=False)
        memory_key=secrets.token_hex(32)
        pair=self.poll(join=True,memoryFingerprint=hashlib.sha256(memory_key.encode()).hexdigest())
        self.assertTrue(self.action("status")["request"]["memoryAvailable"])
        with self.assertRaisesRegex(desktop.Problem,"api.scope"):
            self.action("approve",code=pair["code"],memory="1",historyImport="1")
        self.assertIsNone(desktop.device(self.db))
        with self.assertRaisesRegex(desktop.Problem,"api.knowledge_model"):
            self.action("approve",code=pair["code"],memory="1")
        self.enterContext(patch.object(desktop,"memory_model",return_value=True))
        view=self.action("approve",code=pair["code"],memory="1")["device"]
        self.assertEqual(view["memoryStatus"],"setup")
        self.assertFalse(view["historyImport"])
        self.assertTrue(view["readOnly"])
        self.assertFalse(view["team"])
        self.assertTrue(self.poll(memoryStatus="trust")["memory"])
        self.assertEqual(self.action("status")["device"]["memoryStatus"],"trust")
        import workspace_status
        with patch.object(workspace_status,"server",return_value={}):
            for state in ("trust","error","ready"):
                self.poll(memoryStatus=state)
                member=workspace_status.team(self.db,{},"codex")["members"][0]
                self.assertEqual(member["memoryStatus"],state)
                self.assertNotIn("roots",member)
        self.assertIsNotNone(desktop.memory_device(self.db,memory_key))
        self.assertIsNone(desktop.memory_device(self.db,self.token))
        with patch.object(desktop,"memory_model",return_value=False):
            self.assertEqual(self.action("status")["device"]["memoryStatus"],"error")
        with patch.object(desktop,"moved",return_value=True):
            self.assertIsNone(desktop.memory_device(self.db,memory_key))
        with self.assertRaisesRegex(desktop.Problem,"api.device_changed"):
            self.action("memory",code="wrong",memory="0")
        self.action("memory",code=pair["code"],memory="0")
        self.assertFalse(self.poll()["memory"])
        self.assertIsNone(desktop.memory_device(self.db,memory_key))

    def test_old_pairing_upgrades_without_enabling_memory(self):
        view=self.action("approve",**self.request)["device"]
        self.assertFalse(view["memoryAvailable"])
        self.assertFalse(view["memory"])
        with self.assertRaisesRegex(desktop.Problem,"api.device_changed"):
            self.action("memory",code=view["code"],memory="1")
        self.poll(memoryVersion=True)
        self.assertFalse(self.action("status")["device"]["memoryAvailable"])
        self.poll(memoryVersion=1)
        self.assertTrue(self.action("status")["device"]["memoryAvailable"])
        self.assertFalse(self.action("status")["device"]["memory"])

    def test_one_time_history_excludes_legacy_capture_and_closes_on_receipt(self):
        knowledge.studio.dbinit(self.db)
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(archive,FEED=root,ROOT=root/"sessions",ACTIVE=root/"active"))
        model=self.enterContext(patch.object(knowledge,"settings",return_value={"model":""}))
        self.info.update(roots=["*"],memoryVersion=1,readOnly=False,team=False)
        pair=self.poll(join=True)
        bound=self.action("approve",code=pair["code"])["device"]
        code=bound["code"]
        with self.assertRaisesRegex(desktop.Problem,"api.knowledge_model"):
            self.action("memory",code=code,memory="1",historyImport="1")
        self.assertFalse(archive.ACTIVE.exists())
        self.assertFalse(self.action("status")["device"]["memory"])
        model.return_value={"model":"fictional"}
        self.assertTrue(self.action("memory",code=code,memory="1",historyImport="1")["device"]["historyImport"])
        self.assertTrue(archive.ACTIVE.exists())
        self.action("memory",code=code,memory="0")
        archive.switch(True)
        with self.db:
            self.assertFalse(archive.poll(self.db,{"seen":1},self.token))
            archive.authorize(self.db,True,archive.device_status(self.db)["device"])
        view=self.action("memory",code=code,memory="1",historyImport="1")["device"]
        self.assertTrue(view["historyImport"])
        self.assertFalse(archive.device_status(self.db)["enabled"])
        self.assertFalse(desktop.device(self.db)["feed"])
        with self.db:
            self.assertFalse(archive.poll(self.db,{"seen":3,"blocked":1},self.token))
        self.assertEqual(self.action("status")["device"]["historyBlocked"],1)
        with self.assertRaisesRegex(archive.Issue,"api.connection_changed"), self.db:
            archive.authorize(self.db,True,archive.device_status(self.db)["device"])
        sid="00000000-0000-0000-0000-000000000001"
        batch=dict(id=sid,offset=0,items=[dict(role="user",text="fictional test")])
        with self.assertRaisesRegex(archive.Issue,"api.archive_changed"), self.db:
            archive.receive(self.db,batch,self.token)
        with self.db:
            receipt=archive.receive(self.db,{"id":sid},self.token)
            batch["generation"]=receipt["generation"]
            self.assertEqual(archive.receive(self.db,batch,self.token),dict(offset=1,written=True))
            self.assertFalse(archive.receive(self.db,batch,self.token)["written"])
            conflict=dict(batch,items={"verify":[dict(role="user",text="different")]})
            self.assertEqual(archive.receive(self.db,conflict,self.token),dict(blocked=True))
        for _ in range(2):
            self.assertFalse(self.poll(historyDone=True)["historyImport"])
        self.assertTrue(self.action("status")["device"]["historyImported"])
        self.assertFalse(self.action("memory",code=code,memory="1",historyImport="1")["device"]["historyImport"])
        with self.assertRaisesRegex(archive.Issue,"api.object_denied"), self.db:
            archive.receive(self.db,batch,self.token)
        self.assertEqual(archive.position(archive.path(sid)),1)
        self.assertTrue(archive.state()["enabled"])

    def test_only_bound_roots(self):
        self.action("approve", **self.request)
        with self.assertRaises(desktop.Problem):
            self.poll(roots=["other"])
        self.poll(threads=[{"id":"foreign", "root":"other"}])
        self.assertEqual(self.action("status")["device"]["threads"], [])
        with self.assertRaises(desktop.Problem):
            self.action("send", root="other", prompt="test")
        with self.assertRaises(desktop.Problem):
            self.action("read", root="project", thread="foreign")

    def test_read_retry_and_duplicate_result(self):
        self.action("approve", **self.request)
        self.poll(threads=[dict(id="a", root="project", name="A", updated=0, status="idle")])
        job = self.action("read", root="project", thread="a")["id"]
        self.assertEqual(self.poll()["job"]["id"], job)
        self.assertEqual(self.poll()["job"]["id"], job)
        self.assertEqual(self.poll(accepted=job)["busy"], job)
        with self.assertRaises(desktop.Problem):
            self.action("forget",code=self.request["code"])
        result = dict(id=job, state="done", text="original")
        self.assertEqual(self.poll(result=result)["ack"], job)
        self.assertEqual(self.poll(result=result | {"text":"second"})["ack"], job)
        self.assertEqual(self.action("status")["tasks"][0]["answer"], "original")
        self.assertNotIn("job", self.poll())


    def test_all_projects_are_derived_from_latest_catalog(self):
        self.info["roots"] = ["*"]
        changed = self.poll(join=True)
        self.assertNotEqual(changed["code"], self.request["code"])
        self.assertTrue(self.action("status")["request"]["allProjects"])
        self.action("approve", **changed)
        rows = [dict(id=str(i), root=f"D:\\Workspace\\project{i}", updated=i,
                     status="idle", name=f"thread-{i}", archived=i==0) for i in range(105)]
        self.poll(threads=rows[:2])
        self.assertEqual(len(self.action("status")["device"]["projects"]), 1)
        self.poll(threads=rows)
        self.assertEqual(len(self.action("status")["device"]["projects"]), 104)
        with self.assertRaises(desktop.Problem):
            self.action("send", root=rows[1]["root"], thread="2", prompt="wrong project")
        with self.assertRaises(desktop.Problem):
            self.action("send", root=rows[0]["root"], thread="0", prompt="archived")
        self.action("read", root=rows[0]["root"], thread="0")
        self.assertEqual(self.poll()["job"]["thread"], "0")

    def test_machine_new_project_and_path_validation(self):
        from unittest.mock import patch
        self.info["roots"] = ["*"]
        self.action("approve", **self.poll(join=True))
        for root in ("..", "*", "D:relative", r"\\host\share", r"C:\file:stream"):
            with self.assertRaises(desktop.Problem):
                self.action("send", root=root, prompt="reject")
        with patch.object(desktop,"vault",return_value={"company":"c","agent":"a"}), \
             patch.object(desktop,"pc",return_value={"companyId":"c","assigneeAgentId":"a","createdByAgentId":"a","id":"issue","identifier":"T-1"}):
            task=self.action("send", root=r"D:\新项目", prompt="test")
        self.assertEqual(task["number"],"T-1")



    def test_failure_never_becomes_an_active_turn_on_paperclip_conflict(self):
        from unittest.mock import patch
        self.action("approve", **self.request)
        with patch.object(desktop,"vault",return_value={"company":"c","agent":"a"}), \
             patch.object(desktop,"pc",return_value={"companyId":"c","assigneeAgentId":"a","createdByAgentId":"a","id":"issue","identifier":"T-1"}) as pc:
            job=self.action("send",root="project",prompt="test")["id"]
            self.db.execute("update jobs set state='working',run='r' where id=?",(job,))
            self.db.commit()
            pc.side_effect=RuntimeError("409")
            self.assertEqual(self.poll(result=dict(id=job,state="failed",text="failure")),{"syncing":job})
            self.assertEqual(self.action("status")["tasks"][0]["state"],"syncing")
            self.assertEqual(self.db.execute("SELECT terminal FROM job_receipts").fetchone()[0],"failed")
            self.assertNotIn("job",self.poll())

    def test_history_is_not_a_task_or_a_hermes_result(self):
        self.action("approve", **self.request)
        self.poll(threads=[dict(id="a", root="project", name="A", updated=0, status="idle")])
        job=self.action("history",root="project",thread="a")["id"]
        self.poll(result=dict(id=job,state="done",text="[]"))
        self.assertFalse(desktop.snapshot(self.db,False)["tasks"])
        self.assertEqual(self.action("history-result",id=job)["answer"],"[]")

class ToolReceiptTests(unittest.TestCase):
    def setUp(self):
        import runpy
        from types import SimpleNamespace
        from unittest.mock import patch
        server=SimpleNamespace(tool=lambda:lambda func:func)
        mcp=SimpleNamespace(MCPServer=lambda name:server)
        with patch.dict(sys.modules,{"mcp.server.mcpserver":mcp}):
            self.api=runpy.run_path(str(Path(desktop.__file__).with_name("codex_tools.py")))
        self.scope=self.api["ask"].__globals__
        self.enterContext(patch.dict(self.scope,Path=lambda _:SimpleNamespace(read_text=lambda:"fixture")))

    def test_tool_transport_loss_and_unknown_response_require_lookup(self):
        import io,json
        from unittest.mock import Mock
        from urllib.error import HTTPError
        for name,lookup in [("codex_assign","codex_list"),("dots_assign","dots_list"),("grok_assign","grok_list")]:
            for failure in [TimeoutError(),HTTPError("fixture",400,"unknown",{},io.BytesIO(
                    json.dumps({"code":"api.member_unconfirmed","error":"unknown"}).encode())),
                    HTTPError("fixture",503,"upstream",{},io.BytesIO(b"unavailable"))]:
                with self.subTest(tool=name,reason=type(failure)):
                    transport=Mock()
                    transport.return_value.open.side_effect=failure
                    self.scope["build_opener"]=transport
                    args=("project","example") if name=="codex_assign" else ("example",)
                    result=self.api[name](*args)
                    self.assertIn(lookup,result["error"])
                    self.assertIn("勿重发",result["error"])
                    transport.return_value.open.assert_called_once()
                    payload=json.loads(transport.return_value.open.call_args.args[0].data)
                    self.assertNotIn("requestId",payload)

    def test_read_failure_remains_a_read_error(self):
        import io
        from unittest.mock import Mock
        from urllib.error import HTTPError
        transport=self.scope["build_opener"]=Mock()
        transport.return_value.open.side_effect=HTTPError("fixture",404,"missing",{},io.BytesIO(b'{"error":"missing"}'))
        self.assertEqual(self.api["codex_result"]("example"),{"error":"missing"})
