"""Synthetic offline fixtures. No running gateway, credentials or external connections."""
from contextlib import contextmanager
import io
import json
import sqlite3
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import app, cloud, delivery, desktop, knowledge, locker, plans, portal, studio, synthesis, vector_api, viking
import workspace_status as ws


class Workbench(unittest.TestCase):
    def setUp(self):
        db=self.db=sqlite3.connect(":memory:")
        db.row_factory=sqlite3.Row
        self.addCleanup(db.close)
        db.executescript("""CREATE TABLE owner(id INTEGER,zone TEXT);
            INSERT INTO owner VALUES(1,'Asia/Shanghai');
            CREATE TABLE external_members(kind TEXT,agent TEXT,name TEXT);""")
        studio.dbinit(db)
        desktop.init(db)
        delivery.schema(db)
        plans.schema(db)
        knowledge.bookmarks(db)
        self.cfg=dict(active=True,model=dict(id="main",url="https://private.invalid",ref="private"),
                      notify="weixin",bindings={"weixin":"private"},channels={"weixin":"private"},homes={"weixin":True})
        studio.save(db,self.cfg)
        self.enterContext(patch.object(locker,"workbench_key",return_value="fixture"))
        self.ready=self.enterContext(patch.object(locker,"read",return_value=False))
        self.enterContext(patch.object(studio,"now",return_value=portal.decode("2026-05-30T16:12:00Z")))
        self.live=self.enterContext(patch.object(studio,"report",return_value=dict(online=True,live={"weixin":"connected"})))
        self.enterContext(patch.object(portal,"identities",return_value=({"bot":"grok"},{"company":"sample"})))
        self.control=self.enterContext(patch.object(plans,"control",return_value=dict(jobs=[
            dict(id="one",ref="private",name="River",state="paused",next=None,prompt="private"),
            dict(id="two",ref="",name="Daily",state="scheduled",next="2026-05-31T01:00:00Z")])))
        self.client=self.enterContext(patch.object(viking,"Client")).return_value
        self.route=dict(kind="agent",edition=True,agent="bot",lang="en")
        db.execute("INSERT INTO plan_routes(ref,job,route) VALUES('private','one',?)",(json.dumps(self.route),))
        self.issue=str(uuid.uuid4())

    @contextmanager
    def connection(self):
        try:yield self.db
        finally:self.db.execute("PRAGMA query_only=OFF")

    def rpc(self,topic="report",*,method="tools/call",name="workspace_status",auth=None,host="web:8080",**args):
        req=dict(jsonrpc="2.0",id=1,method=method,params=dict(name=name,arguments=dict(topic=topic,**args),
                                                             protocolVersion="2025-11-25"))
        raw=json.dumps(req).encode()
        env=dict(HTTP_HOST=host,PATH_INFO="/internal/workbench/mcp",REQUEST_METHOD="POST",
                 HTTP_AUTHORIZATION="Bearer "+(auth or locker.status_key("fixture")),CONTENT_LENGTH=str(len(raw)))
        env["wsgi.input"]=io.BytesIO(raw)
        status=[]
        with patch.object(app,"connect",self.connection):
            data=b"".join(app.app(env,lambda s,h:status.append(s)))
        self.assertNotIn(b"private",data)
        return int(status[0].split()[0]),json.loads(data) if data else {}

    def read(self,topic="report",**args):
        old=self.db.total_changes
        status,data=self.rpc(topic,**args)
        self.assertEqual(status,200)
        self.assertEqual(old,self.db.total_changes)
        self.assertFalse(data["result"].get("isError"))
        return json.loads(data["result"]["content"][0]["text"])

    def enqueue(self,key="x",at="2026-05-30T16:01:00Z",**fields):
        plans.enqueue(self.db,key,"Sample",dict(self.route,**fields),job="one",instant=at,prompt="private")

    def publish(self):
        self.enqueue()
        doc=viking.LIBRARY+"/edition-x.md"
        self.client.return_value={"uri":doc}
        token=delivery.enqueue(self.db,"test",studio.destination(self.cfg),"private")
        self.db.execute("UPDATE occurrences SET state='done',route=NULL,issue=?,document=?,notices=?",
                        (self.issue,doc,token))
        return doc

    def test_http_contract_and_write_denial(self):
        for other in ("fixture","personal","team",""):
            self.assertEqual(self.rpc(auth=other or "none")[0],403)
        self.assertEqual(self.rpc(host="not-public.invalid")[0],403)
        self.assertEqual(self.rpc(method="initialize")[1]["result"]["capabilities"],{"tools":{}})
        tools=self.rpc(method="tools/list")[1]["result"]["tools"]
        self.assertEqual([t["name"] for t in tools],["workspace_status"])
        self.assertTrue(tools[0]["annotations"]["readOnlyHint"])
        for request in [dict(name="send"),dict(topic="invite"),dict(action="trigger"),dict(role="owner"),
                        dict(id=[]),dict(topic="task",id="../../private")]:
            self.assertTrue(self.rpc(**request)[1]["result"]["isError"])
        self.control.assert_not_called()
        with patch.dict(ws.READERS,report=lambda db,*_:db.execute("DELETE FROM studio")):
            self.assertTrue(self.rpc()[1]["result"]["isError"])
        self.assertTrue(studio.config(self.db)["active"])
        studio.save(self.db,dict(self.cfg,active=False))
        self.assertTrue(self.rpc()[1]["result"]["isError"])

    def test_midnight_edited_plan_and_missing_backend(self):
        self.enqueue("yesterday","2026-05-30T15:59:59Z")
        self.enqueue("other",edition=False)
        self.enqueue()
        self.db.execute("UPDATE occurrences SET state='failed',route=NULL,detail='api.edition_parts' WHERE id='x'")
        self.db.execute("UPDATE plan_routes SET retired=1")
        self.control.side_effect=TimeoutError("private")
        data=self.read()
        self.assertTrue(data["plansUnavailable"])
        self.assertEqual(len(data["today"]),1)
        self.assertEqual(data["today"][0]["state"],"failed")
        self.assertEqual(set(data["today"][0]["reason"]),{"zh-CN","en"})
        self.assertNotIn("delivery",data["today"][0])

    def test_older_receipts_and_running_or_absent_jobs(self):
        self.assertEqual(self.read()["today"],[])
        self.enqueue()
        self.assertEqual(self.read()["today"][0]["state"],"queued")
        self.db.execute("UPDATE occurrences SET edition_day=NULL,route=NULL,state='failed'")
        self.assertTrue(self.read()["today"][0]["editionUnconfirmed"])
        self.db.execute("UPDATE occurrences SET instant='2026-05-30T15:58:00Z'")
        self.assertEqual(self.read()["today"],[])
        plans.schema(self.db)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM occurrences").fetchone()[0],1)

    def test_publication_and_delivery_are_distinct(self):
        doc=self.publish()
        for state in ("waiting","sending","sent","unconfirmed","contact","detached"):
            self.db.execute("UPDATE forwards SET state=?",(state,))
            data=self.read()
            self.assertEqual([p["id"] for p in data["plans"]],["one"])
            run=data["today"][0]
            self.assertEqual(run["publication"]["id"],doc)
            self.assertEqual(run["delivery"]["state"],state)
            self.assertIn("recipient unknown",data["evidence"])
        self.assertEqual(self.read(id=doc)["today"][0]["publication"]["id"],doc)
        studio.save(self.db,dict(self.cfg,bindings={"weixin":"changed"}))
        self.assertFalse(self.read()["today"][0]["delivery"]["sameDestination"])
        self.db.execute("UPDATE occurrences SET notices=''")
        self.assertEqual(self.read()["today"][0]["delivery"]["state"],"no_push_destination_at_run")
        self.client.side_effect=TimeoutError("private")
        self.assertNotIn("id",self.read()["today"][0]["publication"])
        self.db.execute("UPDATE occurrences SET document='private'")
        self.assertNotIn("publication",self.read()["today"][0])
        self.assertTrue(all(c.args==("list",) for c in self.control.call_args_list))

    def test_compile_manual_version_receipt_stays_separate(self):
        self.ready.return_value=True
        uri=viking.COMPILED+"/briefing/2026-05-31.md"
        self.client.ls.return_value=dict(result=[dict(uri=uri,modTime="2026-05-30T17:03:00Z")],has_more=False)
        self.client.raw.return_value=dict(result="private")
        self.client.side_effect=lambda path,**kw:{"uri":uri}
        tag=delivery.code(json.dumps([uri,studio.destination(self.cfg),"private"]))
        delivery.enqueue(self.db,"briefing-"+tag,studio.destination(self.cfg),"private")
        with patch.object(synthesis,"saved",return_value={"auto_update":True}), \
             patch.object(synthesis,"history",return_value=[dict(status="partial")]):
            brief=self.read()["briefing"]
            self.assertEqual(brief["runs"],[{"status":"partial"}])
            self.assertEqual(brief["recentToday"][0]["currentVersionAndDestination"]["state"],"waiting")
            self.client.raw.return_value=dict(result="changed")
            item=self.read()["briefing"]["recentToday"][0]
            self.assertEqual(item["currentVersionAndDestination"]["state"],"no_matching_receipt")

    def test_partial_services_leave_verified_receipts_available(self):
        doc=self.publish()
        self.live.side_effect=TimeoutError("private")
        self.ready.return_value=True
        self.client.ls.side_effect=TimeoutError("private")
        with patch.object(synthesis,"saved",return_value={"auto_update":False}), \
             patch.object(synthesis,"history",side_effect=TimeoutError("private")):
            data=self.read()
            self.assertEqual(data["today"][0]["publication"]["id"],doc)
            self.assertEqual(data["currentChannel"]["state"],"unknown")
            self.assertTrue(data["briefing"]["runsUnavailable"] and data["briefing"]["outputsUnavailable"])
            self.assertFalse(data["briefing"]["auto_update"])

    def test_team_pending_and_channel_status_without_binding_material(self):
        for key in ("a","b"):self.db.execute("INSERT INTO external_members VALUES(?,?,'Twins')",("grok:"+key,key))
        with patch.object(cloud,"handle",side_effect=[dict(phase="approval",binding="private"),
                dict(phase="checking",grokWake="delivered",code="private")]) as handler:
            members=self.read("team",id="grok")["members"]
            self.assertEqual([r["id"] for r in members],["a","b"])
            self.assertEqual([r["phase"] for r in members],["approval","checking"])
            self.assertTrue(all(c.args[1]=="state" for c in handler.call_args_list))
        self.assertEqual(self.read("channels")["channels"][0]["state"],"connected")

    def test_routes_use_actual_settings_and_distinguish_equal_names(self):
        studio.save(self.db,dict(self.cfg,routes={"vision":self.cfg["model"],"background_review":self.cfg["model"]},
                                followRoles=["vision"]))
        with patch.object(knowledge,"settings",return_value=dict(mode="follow",modelId="",models=[],model="",
                          incompatible=True,paused=True)),patch.object(vector_api,"status",return_value=dict(
                          key="private",local=True,stage="ready",model="BGE")):
            routes={r["id"]:r for r in self.read("model")["routes"]}
            self.assertEqual(routes["workbench"]["mode"],"follow")
            self.assertEqual(routes["vision"]["mode"],"follow")
            self.assertEqual(routes["background_review"]["mode"],"fixed")
            self.assertTrue(routes["extract"]["incompatible"])
            self.assertEqual(routes["search"]["model"],"BGE")
            self.assertEqual(self.read("model",id="fallback")["routes"][-1]["mode"],"off")

    def test_task_result_and_library_scope(self):
        doc=self.publish()
        with patch.object(portal,"details",return_value=dict(id=self.issue,agent="a",status="done",body="private",
                messages=[dict(agent="a",body="private")])):
            task=self.read("task",id=self.issue)
            self.assertTrue(task["assigneeReply"])
            self.assertEqual(task["report"]["id"],doc)
        self.ready.return_value=True
        self.assertTrue(self.rpc("library",id=doc)[1]["result"]["isError"])
        studio.save(self.db,dict(self.cfg,recall=["workbench"],autoLearning="private"))
        self.assertTrue(self.read("library")["automatic"])
        self.assertTrue(self.rpc("library",id="viking://user/personal/sessions/private")[1]["result"]["isError"])
        with patch.object(viking,"Client",return_value=self.client) as factory:
            self.assertEqual(self.read("library",id=doc)["sharedItem"]["uri"],doc)
            factory.assert_called_once_with("workbench")

    def test_automatic_learning_not_a_shared_read_grant(self):
        self.ready.return_value=True
        studio.save(self.db,dict(self.cfg,autoLearning="private",knowledge=self.cfg["model"],recall=[]))
        flags=self.read("library")
        self.assertTrue(flags["automatic"] and flags["experienceRecall"])
        self.assertFalse(flags["workbenchRecall"])
        self.assertTrue(self.rpc("library",id=viking.LIBRARY+"/sample.md")[1]["result"]["isError"])
        studio.save(self.db,dict(self.cfg,autoLearning="private",knowledge=None))
        self.assertTrue(self.read("library")["extractionPaused"])

    def test_named_action_targets(self):
        actions={"model":"Model settings","learning":"Automatic learning","model:extract":"知识提炼",
                 **{"model:"+role:role for role in studio.roles}}
        invalid={"unknown:role":"Absent parent","model:key:more":"Nested","model:/uri":"Invalid",
                 "model:secret":"password=private","model:bad":["not a caption"]}
        page=json.dumps({"actions":{**invalid,**actions}})
        self.assertEqual(studio.page_context(page)["actions"],actions)
        import i18n
        for key in ("en","zh-CN"):
            labels=i18n.packs()[key]["messages"]
            names={"model":labels["ui.model_settings"],"learning":labels["lib.learning"],
                   "model:search":labels["vector.title"],"model:extract":labels["ui.extraction_model"],
                   "model:main":labels["ui.main_model"],
                   **{"model:"+role:labels["ui.role_"+role] for role in studio.roles}}
            self.assertEqual(studio.page_context(json.dumps({"actions":names}))["actions"],names)

    def test_schedule_and_untrusted_page_context(self):
        self.control.side_effect=[self.control.return_value,dict(items=[dict(status="failed",error="private")])]
        self.assertEqual(self.read("schedule",id="one")["runs"],[dict(status="failed")])
        page=json.dumps(dict(view="home",actions=dict(task="Task",newfeature="Example"),form="private",
            object=dict(type="task",id=self.issue,description="private"),lang="en",overlay=[1,2,3,4],
            sections=[dict(title="Status",rect=[1,2,3,4],visible="private",controls=["password=private","Next"])]))
        with patch.object(studio,"gateway",return_value=({"choices":[{"message":{"content":"ok"}}]},{})) as gateway:
            for who in ("personal","workbench"):
                cid=studio.chats(self.db,"new",dict(persona=who))["id"]
                studio.chats(self.db,"say",dict(id=cid,value="Where?",page=page,persona=who))
                msg=gateway.call_args.args[1]["messages"][0]["content"]
                self.assertNotIn("private",msg)
                if who=="personal":self.assertEqual(msg,"Where?")
                else:
                    self.assertIn(self.issue,msg)
                    self.assertIn("newfeature",msg)
                    self.assertIn("workspace_status",msg)
                    self.assertEqual(msg.partition("\n【用户问题】")[2],"Where?")
        self.assertEqual(studio.question_with_page("Hi","private"),"Hi")


if __name__=="__main__":unittest.main()
