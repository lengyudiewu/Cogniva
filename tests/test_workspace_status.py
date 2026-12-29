"""Synthetic offline fixtures. No running gateway, credentials or external connections."""
from contextlib import contextmanager
import io
import json
import sqlite3
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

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
        cloud.delivery_schema(db)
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

    def test_query_layout_and_gateway_without_edit_or_profile_secrets(self):
        portal.update(self.db,dict(value=json.dumps(dict(cards=list(reversed(portal.CARDS)),counts=dict(team=7)))))
        portal.update(self.db,dict(scope="seats",value=json.dumps(dict(seats=["private"]))))
        layout=self.read("customize")
        self.assertEqual(layout["cards"],list(reversed(portal.CARDS)))
        self.assertEqual(layout["counts"],{"team":7})
        self.assertNotIn("seats",layout)
        self.assertTrue(self.rpc("customize",value={})[1]["result"]["isError"])
        self.live.return_value=dict(online=False,failed=True,degraded=True,stage="api.gateway_degraded",
                                    reason="private",rev="private",homes=dict(weixin="private"))
        for values in [self.read("team",id="hermes")["members"][0],self.read("model",id="main")["gateway"],
                       self.read("channels")]:
            self.assertTrue(values["failed"] and values["degraded"] and not values["online"])
            self.assertEqual(values["stage"],"api.gateway_degraded")

    def test_approval_status_readonly_and_disallowed_private_experience(self):
        data=dict(id=self.issue,companyId="sample",status="pending",type="hire_agent",payload=dict(name="private"))
        with patch.object(desktop,"pc",side_effect=[data,TimeoutError()]) as native:
            result=self.read("approval",id=self.issue)
            self.assertTrue(result["itemsMissing"])
            self.assertEqual(result["status"],"pending")
            self.assertTrue(self.rpc("approval",id=self.issue,decision="approve")[1]["result"]["isError"])
            self.assertEqual(native.call_count,2)
            self.assertTrue(all(len(c.args)==2 for c in native.call_args_list))
        self.ready.return_value=True
        studio.save(self.db,dict(self.cfg,recall=["workbench"],autoLearning=True))
        uri="viking://user/owner/memories/experiences/fixture.md"
        self.assertTrue(self.rpc("library",id=uri)[1]["result"]["isError"])
        self.client.assert_not_called()

    def test_task_earlier_comment_does_not_answer_followup(self):
        row=dict(id=self.issue,companyId="sample",status="in_progress",assigneeAgentId="a",
                 createdAt="2026-01-01T00:00:00Z")
        comments=[dict(authorUserId="owner",body="private",createdAt="2026-01-01T00:03:00Z"),
                  dict(authorAgentId="a",body="private",createdAt="2026-01-01T00:02:00Z")]
        with patch.object(desktop,"pc",side_effect=[row,comments]):
            result=self.read("task",id=self.issue)
            self.assertFalse(result["assigneeReply"])
            self.assertEqual(result["target"],dict(action="task",id=self.issue))

    def test_later_reports_and_unconfirmed_schedule_history(self):
        for i in range(13):self.enqueue("r"+str(i))
        first=self.read("report")
        later=self.read("report",page=2)
        self.assertTrue(first["moreRuns"])
        self.assertEqual(len({r["id"] for r in first["today"]+later["today"]}),13)
        cursor="2026-01-20T00:00:00Z"
        jobs=dict(jobs=[dict(id="one",ref="private",name="River",state="scheduled",unconfirmed=True)])
        self.control.side_effect=[jobs,dict(items=[dict(status="failed",claimed_at=cursor)],more=True),
                                  jobs,dict(items=[],more=False)]
        first=self.read("schedule",id="one")
        self.assertTrue(first["jobs"][0]["unconfirmed"])
        self.assertEqual(first["cursor"],cursor)
        self.assertEqual(self.read("schedule",id="one",cursor=cursor)["runs"],[])
        self.assertEqual(self.control.call_args.kwargs["cursor"],cursor)

    def test_schedule_partial_compile_and_exact_receipt(self):
        with patch.object(synthesis,"schedules") as schedules:
            self.assertTrue(self.read("schedule")["compileUnavailable"])
            schedules.assert_not_called()
        self.ready.return_value=True
        def partial(client,*,skip_drift,drifted):
            self.assertTrue(skip_drift)
            drifted.append("unmanaged")
            return [dict(id="compile:ok",state="scheduled",name="private")]
        with patch.object(synthesis,"schedules",partial),patch.object(synthesis,"history") as history:
            page=self.read("schedule")
            history.assert_not_called()
        self.assertEqual(page["compile"],[dict(id="compile:ok",state="scheduled")])
        self.assertTrue(page["compileIncomplete"])
        self.assertNotIn("compileUnavailable",page)
        self.enqueue()
        self.db.execute("UPDATE occurrences SET execution='same' WHERE id='x'")
        runs=[dict(id="same",status="done"),dict(id="other",status="done")]
        self.control.side_effect=[self.control.return_value,dict(items=runs)]
        result=self.read("schedule",id="one")
        self.assertEqual(result["runs"],[dict(status="done",target=dict(action="schedule",id="receipt:x")),dict(status="done")])

    def test_no_cursor_or_search_for_unrelated_topic(self):
        for topic,args in [("model",dict(q="test")),("usage",dict(page=True)),("pending",dict(cursor=-1)),
                           ("task",dict(q="password=private")),("team",dict(page=0)),("team",dict(cursor=1000))]:
            with self.subTest(topic=topic):
                self.assertTrue(self.rpc(topic,**args)[1]["result"]["isError"])
        self.control.assert_not_called()

    def test_usage_without_schema_or_sensitive_price_and_model_labels(self):
        import meter
        with patch("meter.read",return_value={}),patch.object(desktop,"pc",return_value=[]):
            report=self.read("usage")
            self.assertEqual(len(report["days"]),7)
            self.assertIn("Hermes",report["missing"])
            self.assertFalse(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='measured_calls'").fetchone())
            meter.record(self.db,"knowledge","private",dict(inputTokens=4,outputTokens=5,cost=.30))
            meter.save(self.db,"prices",dict(exchange=7,plans=[dict(start="2020-01-01",end="",
                       fee=31,members=["codex"],label="private")]))
            data=self.read("usage",id="1")
            self.assertEqual((data["input"],data["output"]),(4,5))
            self.assertAlmostEqual(data["metered"],2.1)
            self.assertNotIn("rates",data)
            self.assertTrue(self.rpc("usage",id="99")[1]["result"]["isError"])

    def test_usage_without_any_priced_record_does_not_report_zero_cost(self):
        import meter
        with patch("meter.read",return_value={}),patch.object(desktop,"pc",return_value=[]):
            empty=self.read("usage",id="1")
            self.assertIsNone(empty["total"])
            self.assertIsNone(empty["metered"])
            self.assertIsNone(empty["input"])
            meter.record(self.db,"knowledge","fixture",dict(inputTokens=4,outputTokens=5))
            unknown=self.read("usage",id="1")
            self.assertTrue(unknown["partial"] and unknown["unpriced"])
            self.assertIsNone(unknown["total"])
            self.assertIsNone(unknown["metered"])
            self.assertEqual((unknown["input"],unknown["output"]),(4,5))
            meter.record(self.db,"knowledge","confirmed-zero",dict(inputTokens=7,outputTokens=0,cost=0))
            known=self.read("usage",id="1")
            self.assertEqual((known["metered"],known["total"],known["input"]),(0,0,11))
            meter.save(self.db,"prices",dict(exchange=7,plans=[dict(start="2020-01-01",end="",
                       fee=31,members=["codex"],label="fixture plan")]))
            with_plan=self.read("usage",id="1")
            self.assertGreater(with_plan["share"],0)
            self.assertEqual(with_plan["total"],with_plan["share"])

    def test_exact_member_state_and_later_pages(self):
        self.db.execute("INSERT INTO desktop(slot,fingerprint,seen,endpoint) VALUES(1,'fixture',0,'old')")
        with patch.object(desktop,"moved",return_value=True):
            self.assertEqual(self.read("team",id="codex")["members"][0]["phase"],"reconnect")
        with patch.object(desktop,"moved",return_value=False):
            self.assertEqual(self.read("team",id="codex")["members"][0]["phase"],"offline")
        for i in range(13):
            self.db.execute("INSERT INTO external_members VALUES(?,?,'Twins')",("grok:"+str(i),str(i)))
        with patch.object(cloud,"handle",return_value=dict(phase="ready")) as native:
            self.assertEqual(self.read("team",id="grok",page=2)["members"][0]["id"],"12")
            self.assertEqual(native.call_count,1)
            self.assertEqual(native.call_args.args[1],"state")
        self.control.return_value["jobs"]=[dict(id=str(i),name="Same",ref="") for i in range(21)]
        self.assertEqual(self.read("schedule",page=2)["jobs"][0]["id"],"20")

    def test_team_grok_reads_roster_once_for_all_statuses(self):
        agents=[str(uuid.UUID(int=i)) for i in range(1,13)]
        self.db.executemany("INSERT INTO external_members VALUES(?,?,'Twins')",
                            [("grok" if i==0 else "grok:"+agent,agent) for i,agent in enumerate(agents)])
        statements=[]
        prefix="/api/companies/sample/"
        native=Mock(return_value={"enabled":False})
        self.db.set_trace_callback(statements.append)
        try:
            with (patch.object(cloud,"management",return_value=(prefix,native)),
                  patch.object(cloud,"ORIGIN","https://fixture.invalid"),
                  patch.object(cloud.public_site,"ENABLED",False)):
                result=self.read("team",id="grok")
        finally:
            self.db.set_trace_callback(None)
        self.assertEqual([row["id"] for row in result["members"]],agents)
        self.assertTrue(all(row["phase"]=="disabled" for row in result["members"]))
        self.assertEqual([c.args[0] for c in native.call_args_list],
                         [prefix+"agents/"+agent+"/grok-binding" for agent in agents])
        self.assertEqual(sum("WHERE kind='grok' OR kind LIKE 'grok:%'" in s for s in statements),1)
        self.assertFalse(any("SELECT agent FROM grok_route" in s for s in statements))

    def test_task_search_and_pending_sanitize_content(self):
        issues=[dict(id=str(uuid.uuid4()),title=title,status="todo",assigneeUserId="user",
                     description="private",identifier="TEST-"+str(i)) for i,title in enumerate(
                     ("Matching","Matching","password=private"))]
        def pc(c,path):
            if "approvals?" in path:return [dict(id=self.issue,type="hire",createdAt="now",status="pending",payload="private")]
            return issues
        with patch.object(desktop,"pc",side_effect=pc) as native:
            data=self.read("task",q="Matching")
            self.assertIn("q=Matching",native.call_args.args[1])
            self.assertEqual([r.get("title") for r in data["items"]],["Matching","Matching",None])
            pending=self.read("pending")
            self.assertEqual(pending["items"][0]["target"],dict(action="approval",id=self.issue))
            self.assertEqual(pending["total"],4)

    def test_extraction_status_never_enumerates_credentials(self):
        studio.save(self.db,dict(self.cfg,knowledgeMode="fixed",knowledge=dict(id="chosen",provider="Test",cabinet="private")))
        with patch("cabinet.available_models",side_effect=AssertionError),patch.object(knowledge,"route_active",return_value=True):
            route=self.read("model",id="extract")["routes"][-1]
            self.assertEqual(route["model"],"chosen")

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

    def test_previous_briefing_never_substitutes_newer_article(self):
        uri=viking.COMPILED+"/briefing/previous.md"
        self.ready.return_value=True
        studio.save(self.db,dict(self.cfg,notify=""))
        self.client.return_value=dict(uri=uri,modTime="2026-05-28T01:12:00Z")
        data=self.read("report",id=uri)
        self.assertEqual(data["briefing"]["selected"]["id"],uri)
        self.assertEqual(data["briefing"]["selected"]["next"]["action"],"channels")
        self.client.ls.assert_not_called()
        self.client.raw.assert_not_called()
        self.client.return_value=dict(uri=uri,access="denied")
        self.assertTrue(self.rpc("report",id=uri)[1]["result"]["isError"])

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
                                followRoles=["vision"],knowledgeMode="follow"))
        with patch.object(knowledge,"extraction_route",return_value=None),patch.object(vector_api,"status",return_value=dict(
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
        self.assertFalse(self.read("library",id=doc)["ready"])
        self.ready.return_value=True
        studio.save(self.db,dict(self.cfg,recall=[],autoLearning="private"))
        self.assertTrue(self.read("library")["automatic"])
        self.assertTrue(self.rpc("library",id="viking://user/personal/sessions/private")[1]["result"]["isError"])
        with patch.object(viking,"Client",return_value=self.client) as factory:
            self.assertEqual(self.read("library",id=doc)["sharedItem"]["uri"],doc)
            factory.assert_called_once_with("workbench")

    def test_task_read_excludes_direct_conversation(self):
        with patch.object(portal,"details",return_value=dict(id=self.issue,privateChat=True)):
            self.assertTrue(self.rpc("task",id=self.issue)[1]["result"]["isError"])

    def test_automatic_learning_not_a_shared_read_grant(self):
        self.ready.return_value=True
        studio.save(self.db,dict(self.cfg,autoLearning="private",knowledge=self.cfg["model"],recall=[]))
        flags=self.read("library")
        self.assertTrue(flags["automatic"] and flags["experienceRecall"])
        self.assertFalse(flags["workbenchRecall"])
        self.assertTrue(flags["sharedSearch"])
        uid=viking.LIBRARY+"/sample.md"
        self.client.return_value=dict(uri=uid,access="read")
        self.assertEqual(self.read("library",id=uid)["sharedItem"]["uri"],uid)
        self.client.return_value=dict(uri=uid,access="denied")
        self.assertTrue(self.rpc("library",id=uid)[1]["result"]["isError"])
        studio.save(self.db,dict(self.cfg,autoLearning="private",knowledge=None))
        self.assertTrue(self.read("library")["extractionPaused"])

    def test_http_restrictions_follow_the_active_site(self):
        with patch.object(ws.public_site,"ENABLED",False):
            self.assertEqual(self.read("server")["protocol"],"unmanaged")
        with patch.object(ws.public_site,"ENABLED",True), \
             patch.object(ws.public_site,"secure",create=True,return_value=False) as secure, \
             patch.object(cloud,"handle",side_effect=AssertionError("locked member queried")):
            site=self.read("server")
            self.assertEqual(site["protocol"],"http")
            self.assertEqual(set(site["requiresHTTPS"]),{"codex",*cloud.LABELS})
            for uid in ("grok","grok:bot","bot","dot","codex"):
                member,=self.read("team",id=uid)["members"]
                self.assertEqual(member["target"],dict(action="server"))
                self.assertEqual(member["phase"],"restricted")
                self.assertNotIn("connectionTarget",member)
            self.assertEqual(self.read("team",id="hermes")["members"][0]["connectionTarget"],"hermes")
            secure.return_value=True
            self.assertEqual(self.read("server")["protocol"],"https")
            self.assertNotIn("requiresHTTPS",self.read("server"))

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

    def test_each_failed_occurrence_links_to_its_own_receipt(self):
        self.control.return_value["jobs"][0].update(state="scheduled",next="2026-05-31T09:00:00+08:00")
        pending=self.read()
        self.assertEqual(pending["today"],[])
        self.assertEqual(pending["plans"][0]["next"],"2026-05-31T09:00:00+08:00")
        self.assertLess(pending["now"],pending["plans"][0]["next"])
        for key,minute,code in [("a",1,"api.plan_member"),("b",2,"api.edition_parts")]:
            self.enqueue(key,f"2026-05-30T16:0{minute}:00Z")
            plans.failure(self.db,dict(id=key),code)
        runs=self.read()["today"]
        self.assertEqual([r["id"] for r in runs],["b","a"])
        self.assertNotEqual(runs[0]["reason"],runs[1]["reason"])
        for r in runs:
            self.assertEqual(r["target"],dict(action="schedule",id="receipt:"+r["id"]))
            detail=self.read("schedule",id=r["target"]["id"])["receipt"]
            self.assertEqual((detail["instant"],detail["reason"]),(r["instant"],r["reason"]))
        self.assertFalse(self.db.execute("SELECT count(*) FROM forwards").fetchone()[0])

    def test_report_without_push_then_an_explicit_earlier_reference(self):
        doc=self.publish()
        studio.save(self.db,dict(self.cfg,notify=""))
        self.db.execute("UPDATE occurrences SET notices=''")
        run=self.read()["today"][0]
        self.assertEqual(run["target"],dict(action="report",id=doc))
        self.assertEqual(run["next"],dict(action="channels"))
        self.assertEqual(run["delivery"]["state"],"no_push_destination_at_run")
        with patch.object(studio,"now",return_value=portal.decode("2026-05-31T17:01:00Z")):
            self.assertFalse(self.read()["today"])
            earlier=self.read(id=doc)
            self.assertFalse(earlier["today"])
            self.assertEqual(earlier["selected"]["editionDay"],"2026-05-31")
            self.assertEqual(earlier["selected"]["target"]["id"],doc)

    def test_exact_grok_binding_continuation_without_invite(self):
        cloud.delivery_schema(self.db)
        ids=[str(uuid.uuid4()) for _ in range(2)]
        for agent in ids:
            self.db.execute("INSERT INTO external_members VALUES(?,?,'Twin')",("grok:"+agent,agent))
        reads=[]
        def lookup(path):
            reads.append(path)
            self.assertTrue(path.endswith("/grok-binding"))
            return dict(enabled=True,resourceUrl="https://audit.invalid/mcp/runner",binding=dict(
                id="private",agentId=path.split("/")[-2],status="pairing",connected=False))
        with patch.object(cloud,"ORIGIN","https://audit.invalid"),patch.object(cloud.public_site,"active",return_value=""), \
             patch.object(cloud,"management",return_value=("companies/fixture/",lookup)):
            result=self.read("team",id="grok")["members"]
            self.assertEqual([p["connectionTarget"] for p in result],["grok:"+a for a in ids])
            self.assertEqual([p["phase"] for p in result],["pairing"]*2)
            self.assertEqual(self.read("team",id=result[1]["connectionTarget"])["members"],[result[1]])
            self.assertIn(ids[1],reads[-1])
            self.db.execute("DELETE FROM external_members WHERE agent=?",(ids[1],))
            self.assertFalse(self.read("team",id=result[1]["connectionTarget"])["members"])
            self.assertEqual(len(reads),3)

    def test_same_model_name_two_providers_and_actual_follow_switch(self):
        import archive
        first=dict(id="equal",provider="First",ref="private-A",url="https://a.invalid")
        second=dict(id="equal",provider="Second",ref="private-B",url="https://b.invalid")
        for mode in ("fixed","follow"):
            cfg=dict(self.cfg,model=first,routes={"workbench":first},knowledge=first,knowledgeMode=mode,
                     refs={"private-A":dict(url=first["url"]),"private-B":dict(url=second["url"])})
            studio.save(self.db,cfg)
            with patch.object(knowledge,"read",return_value=True),patch.object(studio,"read",return_value={}), \
                 patch.object(studio,"write"),patch.object(studio,"model",return_value=second), \
                 patch.object(archive,"state",return_value={"enabled":False}):
                self.assertNotIn("lastMainChange",self.read("model",id="extract"))
                studio.configure_model(self.db,cfg,{})
                actual=knowledge.settings(self.db)
                with patch.object(studio,"activate",side_effect=AssertionError), \
                     patch.object(studio,"http",side_effect=AssertionError):
                    result=self.read("model",id="extract")
                main,extract=result["routes"]
                self.assertEqual(main["model"],extract["model"])
                self.assertEqual(extract["mode"],actual["mode"])
                self.assertEqual(extract["provider"],actual["extraction"]["provider"])
                self.assertEqual(extract["provider"],"First" if mode=="fixed" else "Second")
                self.assertEqual(result["lastMainChange"]["changedBindings"],["extract"] if mode=="follow" else [])

    def test_live_task_progress_overrides_older_publication(self):
        doc=self.publish()
        item=dict(id=self.issue,status="in_progress",agent="one",messages=[dict(agent="one",body="private")])
        with patch.object(portal,"details",return_value=item):
            for phase in ("in_progress","blocked","in_review","cancelled","done"):
                item["status"]=phase
                data=self.read("task",id=self.issue)
                self.assertEqual(data["status"],phase)
                self.assertEqual(data["target"],dict(action="report",id=doc) if phase=="done" else
                                 dict(action="task",id=self.issue))
            self.client.side_effect=TimeoutError()
            self.assertEqual(self.read("task",id=self.issue)["target"]["id"],self.issue)

    def test_native_session_across_pages_and_feedback_isolation(self):
        import autolearn
        previous=dict(type="report",id=viking.LIBRARY+"/edition-a.md")
        current=dict(type="task",id=self.issue)
        feedback=dict(type="model",id="extract",state="opened")
        page=dict(actions=dict(task="Task",report="Report",model="Models",more="More"),
                  descriptions=dict(more="Fresh capability",hidden="private"),object=previous,lang="en")
        def send(cid,text):
            return studio.chats(self.db,"say",dict(id=cid,persona="workbench",value=text,page=json.dumps(page)))
        def new():
            return studio.chats(self.db,"new",dict(persona="workbench"))["id"]
        calls=[]
        def gateway(path,payload=None,headers=None,*a,**kw):
            if not payload:raise TimeoutError()
            self.assertEqual(path,"/p/workbench/v1/chat/completions")
            sid=headers["X-Hermes-Session-Id"]
            self.assertEqual(len(payload["messages"]),1)
            msg=payload["messages"][0]["content"]
            self.assertNotIn("private",msg)
            fields=json.loads(msg.splitlines()[0].split("】",1)[1])
            calls.append((sid,headers["X-Hermes-Session-Key"],fields,msg))
            return {"choices":[{"message":{"content":"ok"}}]},{"X-Hermes-Session-Id":sid}
        with patch.object(studio,"gateway",side_effect=gateway),patch.object(autolearn,"recall",return_value=None):
            first=new()
            send(first,"About this report")
            page.update(view="home",object=dict(current,body="private"),previous=dict(previous,form="private"),
                        feedback=dict(feedback,error="private",password="private"))
            send(first,"Compare that report with this task")
            send(new(),"New topic")
        self.assertEqual(calls[0][:2],calls[1][:2])
        self.assertNotEqual(calls[1][:2],calls[2][:2])
        self.assertEqual(calls[1][2]["previous"],previous)
        self.assertEqual(calls[1][2]["object"],current)
        self.assertEqual(calls[1][2]["feedback"],feedback)
        self.assertNotIn("About this report",calls[1][3])
        self.assertEqual(calls[1][2]["descriptions"],{"more":"Fresh capability"})
        self.assertNotIn("previous",calls[2][2])
        self.assertNotIn("feedback",calls[2][2])
        self.assertEqual([r[0] for r in self.db.execute("SELECT question FROM turns WHERE chat=? ORDER BY id",(first,))],
                         ["About this report","Compare that report with this task"])
        for state in ("waiting","failed","completed","cancelled","stale","unavailable"):
            page["feedback"]["state"]=state
            self.assertEqual(studio.page_context(json.dumps(page))["feedback"]["state"],state)
        del page["actions"]["report"]
        page["feedback"]["state"]="private"
        clean=studio.page_context(json.dumps(page))
        self.assertNotIn("previous",clean)
        self.assertNotIn("feedback",clean)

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
