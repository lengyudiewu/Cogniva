"""The clock belongs to Hermes. These tests cover Cogniva's routing and delivery boundaries."""
import calendar
from contextlib import closing
import io
from urllib.error import HTTPError
import datetime as dt
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import app, delivery, locker, parcels, plans, portal, studio, viking


class Plans(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE owner(id INT, zone TEXT)")
        self.db.execute("INSERT INTO owner VALUES(1,'Asia/Shanghai')")
        plans.schema(self.db)
        delivery.schema(self.db)
        self.member=str(uuid.uuid4())
        self.cfg={"notify":"weixin","bindings":{"weixin":"peer-a"}}
        for target,answer in [(studio,"config"),(studio,"report"),(locker,"read"),(portal,"identities")]:
            value={"config":self.cfg,"report":{"live":{"weixin":"connected"}},
                   "read":"stamp-1","identities":({self.member:"dot"},None)}[answer]
            p=patch.object(target,answer,return_value=value)
            setattr(self,answer,p.start());self.addCleanup(p.stop)

    def test_daily_reports_are_private_and_forward_only_after_confirmation(self):
        import knowledge,synthesis
        spec=synthesis.job_spec("briefing")
        self.assertEqual(spec["skill"],synthesis.EXAMPLES+"daily-report")
        self.assertEqual(spec["from"],[viking.LIBRARY,viking.INBOX])
        uri=spec["to"]+"/2026-12-27.md"
        with patch.object(knowledge,"read",return_value=True),patch.object(knowledge,"Client") as create:
            client=create.return_value
            client.raw.return_value={"result":"Fictional daily report"}
            client.return_value={'uri':uri}
            def call(action="read",**args):return knowledge.handle(self.db,action,dict(uri=uri,**args))
            report=call()
            self.assertEqual(report["kind"],"report")
            self.assertFalse(report["shared"])
            self.assertNotIn("peer-a",json.dumps(report))
            self.assertEqual(self.db.execute("SELECT count(*) FROM forwards").fetchone()[0],0)
            for _ in range(2):
                self.assertEqual(call("forward-briefing",tag=report["deliveryTag"])["status"],"waiting")
            self.cfg["bindings"]["weixin"]="peer-b"
            with self.assertRaises(studio.Issue):call("forward-briefing",tag=report["deliveryTag"])
            self.cfg["bindings"]["weixin"]="peer-a"
            client.raw.return_value={"result":"Changed text"}
            with self.assertRaises(studio.Issue):call("forward-briefing",tag=report["deliveryTag"])
            with self.assertRaises(studio.Issue):call("forward-briefing",tag=report["deliveryTag"],role="dot")
            self.assertEqual([tuple(x) for x in self.db.execute("SELECT text,route FROM forwards")],
                             [("Fictional daily report","weixin:peer-a")])

    def test_workspace_calendar(self):
        def parse(cadence,at="00:03",**params):
            return plans.timing(dict(repeat=cadence,time=at,**params),"Asia/Shanghai")
        self.assertEqual(parse('daily'),'3 0 * * *')
        self.assertEqual(parse("weekly",week="1,1,3,7"),"3 0 * * 1,3,0")
        self.assertEqual(parse("monthly","23:59",month="31"),"59 23 31 * *")
        self.assertEqual(parse("once",date="2098-01-01"),"2098-01-01T00:03:00+08:00")
        self.assertRaises(studio.Issue,parse,"weekly",week="8")
        self.assertRaises(studio.Issue,parse,"weekly",week="")
        self.assertRaises(studio.Issue,parse,"daily","24:00")
        self.assertRaises(studio.Issue,parse,"once",date="2000-12-31")
        # New York skips 02:30 on the second Sunday in March.
        sundays=[w[6] for w in calendar.monthcalendar(2098,3) if w[6]]
        self.assertRaises(studio.Issue,plans.timing,dict(repeat="once",time="02:30",
            date=f"2098-03-{sundays[1]:02d}"),"America/New_York")

    def test_one_time_schedule_uses_next_occurrence_in_repeated_hour(self):
        data=dict(repeat="once",time="01:30",date="2027-11-07")
        for hour,offset in ((5,"-04:00"),(6,"-05:00"),(7,None)):
            now=dt.datetime(2027,11,7,hour,10,tzinfo=dt.timezone.utc)
            with patch.object(plans.time,"time",return_value=now.timestamp()):
                if offset:
                    self.assertEqual(plans.timing(data,"America/New_York"),"2027-11-07T01:30:00"+offset)
                else:
                    self.assertRaises(studio.Issue,plans.timing,data,"America/New_York")

    def test_renaming_paused_once_does_not_reschedule_into_repeated_hour(self):
        self.db.execute("UPDATE owner SET zone='America/New_York'")
        data=dict(op="edit",request=uuid.uuid4().hex,kind="backup",name="New title",
                  repeat="once",time="01:30",date="2027-11-07",scopes="resources",revision="r")
        row=dict(id="fixture",ref=uuid.uuid4().hex,target=dict(kind="backup"),revision="r",
                 schedule=dict(kind="once",run_at="2027-11-07T01:30:00-04:00"),
                 name="Old title",prompt="",paused=True)
        now=dt.datetime(2027,11,7,6,10,tzinfo=dt.timezone.utc)
        with patch.object(plans.time,"time",return_value=now.timestamp()),patch.object(plans,"control") as control:
            with self.assertRaisesRegex(studio.Issue,"api.plan_time"):
                plans.save(self.db,data,row)
            control.assert_not_called()
            row.update(zone="America/New_York",schedule=dict(kind="once",run_at="2027-11-07T06:30:15Z"))
            self.assertEqual(plans.timing(data,"UTC",row),"2027-11-07T01:30:15-05:00")
            self.assertEqual(plans.timing(dict(data,time="01:40"),"America/New_York",row),
                             "2027-11-07T01:40:00-05:00")

    def test_custom_cron_preserves_native_expression_and_plan_proof(self):
        expression="15 9 * OCT SAT"
        data=dict(repeat="cron",expression="   15 9 *  OCT SAT ")
        self.assertEqual(plans.timing(data,"Asia/Shanghai"),expression)
        result=dict(name="Fixture",prompt="",schedule=dict(kind="cron",expr=expression))
        self.assertEqual(plans.native_proof(result),plans.proof("Fixture","",expression))
        for invalid in ("0 9 * *", "0 9 * * * 0", "every weekday at 9am", "0 9 * * *;"):
            with self.assertRaisesRegex(studio.Issue,"api.plan_cron"):
                plans.timing(dict(data,expression=invalid),"Asia/Shanghai")

    def test_native_cron_validation_uses_existing_parser_and_timezone(self):
        from unittest.mock import Mock
        from plan_native import InvalidCron, parse_timing
        schedule=dict(kind="cron",expr="0 9 * * MON-FRI")
        jobs=Mock()
        jobs.parse_schedule.return_value=schedule
        jobs.compute_next_run.return_value="2099-06-05T09:00:00+08:00"
        req=dict(expression=schedule["expr"],custom_cron=True)
        self.assertEqual(parse_timing(jobs,req,"Asia/Shanghai"),schedule)
        jobs.parse_schedule.assert_called_once_with(req["expression"],timezone="Asia/Shanghai")
        jobs.compute_next_run.assert_called_once_with(schedule,timezone="Asia/Shanghai")
        jobs.compute_next_run.return_value=None
        with self.assertRaises(InvalidCron):parse_timing(jobs,req,"Asia/Shanghai")
        jobs.parse_schedule.side_effect=ValueError()
        with self.assertRaises(InvalidCron):parse_timing(jobs,req,"Asia/Shanghai")

    def test_cron_resolves_invalid_input_without_retaining_pending_write(self):
        token=uuid.uuid4().hex
        data=dict(op="create",request=token,kind="backup",name="Test",scopes="resources",
                  repeat="cron",expression="61 9 * * *",zone="Asia/Shanghai")
        with patch.object(plans,"control",side_effect=studio.Issue("api.plan_cron")) as control:
            with self.assertRaisesRegex(studio.Issue,"api.plan_cron"):
                plans.save(self.db,data)
            control.assert_called_once_with("create",ref=token,retry=False,name="Test",
                                            prompt="",expression="61 9 * * *",custom_cron=True)
        self.assertIsNone(self.db.execute("SELECT request FROM plan_writes").fetchone())

    def test_plan_keeps_original_desktop_binding_while_offline(self):
        from unittest.mock import Mock
        import desktop,team
        agent=self.member
        self.db.execute("CREATE TABLE IF NOT EXISTS external_members(kind,agent,name)")
        computer=dict(fingerprint="first-device",team="yes",roots='["*"]',seen=time.time())
        self.identities.return_value=({agent:"codex"},{'agent':agent,'company':'company'})
        member=dict(id=agent,name="Codex",role="codex",status="idle")
        current=Mock(return_value=computer)
        native=dict(id=agent,companyId="company",lifecycleState="ready",status="idle",adapterType="http")
        with (patch.object(portal,"roster",return_value=[member]),
             patch.object(team,"vault",return_value=self.identities.return_value[1]),
             patch.object(desktop,"device",current), patch.object(desktop,"moved",return_value=False),
             patch.object(desktop,"team_models",return_value=["existing-model","other-model"]),
             patch.object(desktop,"pc",return_value=[native]) as wire):
            data=dict(kind="agent",agent=agent,prompt="Check.",name="Proof",repeat="daily",time="08:00",
                      edition="1",models=json.dumps({agent:"existing-model"}))
            previous,_=plans.spec(self.db,data)
            self.assertEqual(previous["bindings"][agent],desktop.avatar_id(computer))
            member["status"]="offline"
            computer["seen"]=0
            offline=plans.options(self.db,listing=True)["members"][0]
            self.assertFalse(offline["available"])
            new=dict(data,time="22:00")
            now,fields=plans.spec(self.db,new,dict(target=previous))
            self.assertEqual(now,previous)
            self.assertEqual(fields["expression"],"0 22 * * *")
            wire.reset_mock()
            with self.assertRaisesRegex(studio.Issue,"api.plan_member"):
                plans.dispatch(self.db,dict(kind="agent",route=json.dumps(previous)))
            wire.assert_called_once_with(self.identities.return_value[1],"companies/company/agents")
            native["status"]="paused"
            with self.assertRaisesRegex(studio.Issue,"api.plan_member"):
                plans.spec(self.db,new,dict(target=previous))
            native["status"]="idle"
            for saved in (None,{**previous,"bindings":{}},
                          {**previous,"agent":"someone-else","partners":[agent]}):
                with self.assertRaisesRegex(studio.Issue,"api.plan_member"):
                    plans.spec(self.db,new,dict(target=saved))
            with self.assertRaisesRegex(studio.Issue,"api.models_changed"):
                plans.spec(self.db,{**new,"models":json.dumps({agent:"other-model"})},dict(target=previous))
            for replacement in (dict(computer,fingerprint="new-device"),dict(computer,team="")):
                current.return_value=replacement
                with self.assertRaisesRegex(studio.Issue,"api.plan_member"):
                    plans.spec(self.db,new,dict(target=previous))

    def test_agent_route_validation(self):
        with patch.object(plans,"options",return_value=[dict(id=self.member)]):
            data=dict(kind="agent",agent=self.member,prompt='Observe.',name='Study',repeat='daily',time='06:30')
            target,params=plans.spec(self.db,data)
            self.assertEqual(target["partners"],[])
            self.assertEqual(params["expression"],"30 6 * * *")
            for invalid in [dict(partners=self.member),dict(agent="not-registered"),dict(partners="other"),
                            dict(prompt=" "),dict(kind="script"),dict(edition="1",repeat="weekly"),
                            dict(name="a\nb"),dict(prompt="password="+"z"*10)]:
                self.assertRaises(studio.Issue,plans.spec,self.db,{**data,**invalid})
        self.assertRaises(studio.Issue,plans.scopes,dict(scopes="settings,credentials"))
        self.assertRaises(studio.Issue,plans.scopes,dict(scopes=""))

    def test_plan_and_receipt_pages(self):
        jobs=[dict(id=str(i),name="Job "+str(i),state="scheduled",ref="",next="2026-05-01T12:30:00Z")
              for i in range(26)]
        jobs[3]["state"]="paused"
        jobs[5]["terminal"]=True
        for i in range(26):
            plans.enqueue(self.db,"receipt"+str(i),"",dict(kind="backup",scopes=["settings"]),job=str(i))
        self.db.execute("UPDATE occurrences SET state='done' WHERE job!='20'")
        data=plans.page_of_jobs(self.db,jobs,dict(size="10",page="1"))
        self.assertEqual((len(data["jobs"]),data["jobs"][0]["id"],data["total"],data["more"]),(10,"20",26,True))
        filtered=plans.page_of_jobs(self.db,jobs,dict(size="10",page="2",filter="paused"))
        self.assertEqual((filtered["jobs"][0]["id"],filtered["page"],filtered["total"]),("3",1,1))
        self.assertRaises(studio.Issue,plans.page_of_jobs,self.db,jobs,dict(filter="nonsense"))
        a,b,c=[plans.receipt_rows(self.db,dict(size="10",page=str(i),kind="backup")) for i in (1,2,42)]
        self.assertEqual((a["total"],b["total"],c["page"],len(c["items"])),(26,26,3,6))
        self.assertEqual(len({r["id"] for p in (a,b,c) for r in p["items"]}),26)
        self.assertFalse(c["more"])

    def test_once_per_native_occurrence(self):
        ref=uuid.uuid4().hex
        self.db.execute("INSERT INTO plan_routes(ref,job,route) VALUES(?,?,?)",
                        (ref,"job",json.dumps(dict(kind="backup",scopes=["settings"],_proof=plans.proof("Copy","","0 0 * * *")))))
        instant="2026-06-01T00:00:00+08:00"
        receipt={"instant":instant,"execution":"exec","name":"Copy","prompt":"","schedule":{"expr":"0 0 * * *"}}
        with patch.object(plans,"control",return_value=receipt) as check:
            self.assertFalse(plans.fire(self.db,ref)["duplicate"])
            self.assertTrue(plans.fire(self.db,ref)["duplicate"])
            check.return_value={**receipt,"execution":"another"}
            self.assertTrue(plans.fire(self.db,ref)["duplicate"])
            check.return_value={**receipt,"execution":"retry","instant":"2026-05-31T16:00:00+00:00"}
            self.assertTrue(plans.fire(self.db,ref)["duplicate"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM occurrences").fetchone()[0],1)
        self.db.execute("UPDATE plan_routes SET retired=1")
        self.assertRaises(studio.Issue,plans.fire,self.db,ref)

    def test_receipt_page_is_bounded(self):
        for _ in range(25):
            request={"request":str(uuid.uuid4()),"scopes":"settings"}
            r=plans.handle(self.db,"backup",request)
            self.assertEqual(plans.handle(self.db,"backup",request),r)
        all_ids=[]
        for n in range(1,4):
            page=plans.handle(self.db,"receipts",dict(size="10",page=str(n),kind="backup"))
            self.assertEqual(page["more"],n<3)
            for row in page["items"]:
                self.assertFalse({"route","payload","text"}&row.keys())
                all_ids.append(row["id"])
        self.assertEqual(len(all_ids),len(set(all_ids)))
        self.assertEqual(len(all_ids),25)
        row=plans.receipt_rows(self.db,dict(receipt=all_ids[-1]))
        self.assertEqual(row["total"],1)
        self.assertEqual(row["items"][0]["id"],all_ids[-1])
        self.assertRaises(studio.Issue,plans.handle,self.db,"receipts",{"size":"5000"})

    def test_day_boundary_keeps_author_and_single_digest(self):
        self.assertEqual(plans.edition(dt.date(2026,5,31),"zh"),"日报、周报、月报")
        self.assertEqual(plans.edition(dt.date(2026,2,28),"en"),"Daily + Monthly")
        self.assertEqual(plans.edition(dt.date(2026,5,24),"en"),"Daily + Weekly")
        self.assertEqual(plans.edition(dt.date(2026,5,25),"en"),"Daily")
        route=dict(kind="agent",notify=plans.notification(self.db),edition=True,agent=self.member,partners=[],lang="zh")
        issue=str(uuid.uuid4())
        plans.enqueue(self.db,"abc","流域",route,instant="2026-05-30T16:01:00Z",prompt="资料")
        self.assertNotIn("inventory",plans.receipt_rows(self.db,{})["items"][0])
        self.db.execute("UPDATE owner SET zone='America/New_York'")
        self.db.execute("UPDATE occurrences SET state='assigned',issue=?",(issue,))
        r=self.db.execute("SELECT * FROM occurrences").fetchone()
        outcome={"status":"done","agent":self.member,"messages":[{"agent":"irrelevant","body":"discard"},
                 {"agent":self.member,"body":"原文 73\r\n---\r\n## 依据\r\n研究完成。"}]}
        with patch.object(locker,'vault'),patch.object(portal,'details',return_value=outcome),patch.object(viking,'Client') as client:
            uri=viking.LIBRARY+"/edition-abc.md"
            client().return_value=dict(root_uri=viking.LIBRARY,created=[uri],updated=[],unchanged=[],vector_status="complete")
            plans.collect(self.db,r)
            client().write.assert_not_called()
            self.assertEqual(client().call_args.args[0],"content/batch-write")
            batch=client().call_args.args[1]
            opts,=batch["operations"]
            self.assertEqual((opts["uri"],opts["content"]),(uri,"## 依据\r\n研究完成。"))
            self.assertEqual((opts["mode"],opts["if_absent"]),("create",True))
            self.assertEqual((batch["wait"],batch["use_snapshot"],batch["processing_mode"]),(True,True,"vectors_only"))
            self.assertIn("issue="+issue,opts["tags"])
            self.assertIn("kind=report",opts["tags"])
            self.assertIn("origin=cogniva",opts["tags"])
            self.assertIn("title=流域 · 日报、周报、月报 · 2026-05-31",opts["tags"])
            self.assertIn("by=dot",opts["tags"])
            self.assertEqual(opts["acl"],viking.PRIVATE)
            self.assertEqual(plans.publication(self.db,issue=issue),uri)
            self.assertEqual(plans.publication(self.db,document=uri),issue)
            self.assertIsNone(plans.publication(self.db,document="viking://resources/outside/edition-abc.md"))
            self.assertIsNone(plans.publication(self.db,issue=str(uuid.uuid4())))
            self.assertEqual(self.db.execute("SELECT text FROM forwards").fetchone()[0],"原文 73")
            self.assertRaises(studio.Issue,plans.paper,r,route,"没有全文",dt.date.today())

    def test_edition_resume_after_local_interruption(self):
        route=dict(kind="agent",notify=plans.notification(self.db),edition=True,agent=self.member,partners=[],lang="zh")
        plans.enqueue(self.db,"abc","流域",route,instant="2026-05-30T16:01:00Z",prompt="资料")
        self.db.execute("UPDATE occurrences SET state='assigned',issue='source'")
        self.db.commit()
        outcome=dict(status="done",agent=self.member,messages=[dict(agent=self.member,body="概要\n---\n原文")])
        snapshots=[]
        with patch.object(locker,"vault"),patch.object(portal,"work",return_value=[dict(id="source",status="done")]), \
             patch.object(portal,"details",return_value=outcome),patch.object(viking,"request",self.edition_store(snapshots)), \
             patch.object(viking,"vault"):
            enqueue=delivery.enqueue
            def interrupted(*args):
                enqueue(*args)
                raise OSError("local interruption before commit")
            with patch.object(delivery,"enqueue",interrupted):
                plans.process(self.db)
            self.assertEqual(self.states(),[])
            self.assertEqual(len(snapshots),1)
            plans.process(self.db)
            plans.process(self.db)
            self.assertEqual(self.states(),[("waiting","概要")])
            self.assertEqual(self.db.execute("SELECT state FROM occurrences").fetchone()[0],"done")
            self.assertEqual(len(snapshots),1)

    def test_edition_existing_unknown_origin_stops_before_forward(self):
        route=dict(kind="agent",notify=plans.notification(self.db),edition=True,agent=self.member,partners=[],lang="zh")
        plans.enqueue(self.db,"abc","流域",route,instant="2026-05-30T16:01:00Z",prompt="资料")
        self.db.execute("UPDATE occurrences SET state='assigned',issue='source'")
        self.db.commit()
        outcome=dict(status="done",agent=self.member,messages=[dict(agent=self.member,body="概要\n---\n原文")])
        old=dict(uri=viking.LIBRARY+"/edition-abc.md",tags=[],content="原文",acl=viking.PRIVATE)
        snapshots=[old]
        with patch.object(locker,"vault"),patch.object(portal,"work",return_value=[dict(id="source",status="done")]), \
             patch.object(portal,"details",return_value=outcome),patch.object(viking,"request",self.edition_store(snapshots)), \
             patch.object(viking,"vault"),patch.object(delivery,"enqueue") as send:
            plans.process(self.db)
            plans.process(self.db)
            send.assert_not_called()
        self.assertEqual(snapshots,[old])
        self.assertEqual(tuple(self.db.execute("SELECT state,detail,document FROM occurrences").fetchone()),
                         ("failed","api.knowledge_exists",None))

    def test_edition_permanent_rejection_and_failed_history_stop(self):
        route=dict(kind="agent",notify=plans.notification(self.db),edition=True,agent=self.member,partners=[],lang="zh")
        plans.enqueue(self.db,"abc","流域",route,instant="2026-05-30T16:01:00Z",prompt="资料")
        outcome=dict(status="done",agent=self.member,messages=[dict(agent=self.member,body="概要\n---\n原文")])
        for stage,code in [("content/batch-write",n) for n in (400,409,413,422)]+[
                ("fs/attrs",400),("acl",503),("content/read",None)]:
            self.db.execute("UPDATE occurrences SET state='assigned',issue='source',route=?,detail=NULL",
                            (json.dumps(dict(route,author="dot",zone="UTC")),))
            self.db.commit()
            snapshots=[]
            calls=[]
            store=self.edition_store(snapshots)
            def request(key,user,path,data=None,**kw):
                calls.append(path)
                if path==stage:
                    if not code:raise TimeoutError()
                    raise HTTPError(viking.SERVICE+"/api/v1/"+path,code,"error",{},io.BytesIO(b"{}"))
                reply=store(key,user,path,data,**kw)
                if path=="content/batch-write":raise TimeoutError("lost receipt")
                return reply
            with self.subTest(stage=stage,code=code),patch.object(locker,"vault"),patch.object(viking,"vault"), \
                 patch.object(portal,"work",return_value=[dict(id="source",status="done")]), \
                 patch.object(portal,"details",return_value=outcome),patch.object(viking,"request",request):
                for _ in range(4):plans.process(self.db)
                rejected=stage=="content/batch-write"
                self.assertEqual(calls.count("content/batch-write"),1 if rejected else 2)
                self.assertEqual(len(snapshots),0 if rejected else 1)
                self.assertEqual(self.states(),[])
                row=self.db.execute("SELECT state,detail,document FROM occurrences").fetchone()
                self.assertEqual(tuple(row),("failed","api.plan_rejected" if rejected else "api.operation_failed",None))

    def test_edition_only_native_path_busy_has_bounded_continuation(self):
        route=dict(kind="agent",notify=plans.notification(self.db),edition=True,agent=self.member,partners=[],lang="zh")
        plans.enqueue(self.db,"abc","流域",route,instant="2026-05-30T16:01:00Z",prompt="资料")
        original=self.db.execute("SELECT route FROM occurrences").fetchone()[0]
        outcome=dict(status="done",agent=self.member,messages=[dict(agent=self.member,body="概要\n---\n原文")])
        busy=dict(conflict_type="path_busy",retryable=True)
        root,other=viking.LIBRARY,"viking://resources/else"
        for case,details in [("persistent",busy),("persistent",dict(busy,resource=root)),
                             ("persistent",dict(busy,uri=root)),("persistent",dict(busy,uri=root,resource=root)),
                             ("other root",dict(busy,uri=other,resource=other)),
                             ("other resource",dict(busy,resource=other,uri=root)),
                             ("other uri",dict(busy,uri=other,resource=root)),
                             ("resource only",dict(busy,resource=other)),("uri only",dict(busy,uri=other)),
                             ("wrong",dict(busy,conflict_type="git_ref_cas")),
                             ("false",dict(busy,retryable=False)),("number",dict(busy,retryable=1)),
                             ("missing",{}),("wrong code",busy),("lost",busy)]:
            self.db.execute("UPDATE occurrences SET state='assigned',issue='source',route=?,detail=NULL WHERE id='abc'",(original,))
            self.db.commit()
            calls=[]
            snapshots=[]
            store=self.edition_store(snapshots)
            def request(key,user,path,data=None,**kw):
                if path=="content/batch-write":
                    calls.append(path)
                    if case=="lost" and len(calls)==1:
                        store(key,user,path,data,**kw)
                        raise TimeoutError()
                    if case!="lost" or len(calls)==2:
                        code="RESOURCE_BUSY" if case=="wrong code" else "CONFLICT"
                        raw=json.dumps(dict(status="error",error=dict(code=code,details=details))).encode()
                        raise HTTPError(viking.SERVICE+"/api/v1/"+path,409,"busy",{},io.BytesIO(raw))
                return store(key,user,path,data,**kw)
            with self.subTest(case=case,details=details),patch.object(locker,"vault"),patch.object(viking,"vault"), \
                 patch.object(portal,"work",return_value=[dict(id="source",status="done")]), \
                 patch.object(portal,"details",return_value=outcome),patch.object(viking,"request",request):
                for tick in range(5):
                    plans.process(self.db)
                    row=self.db.execute("SELECT state,detail,route FROM occurrences").fetchone()
                    if case=="persistent" and tick<2:
                        self.assertFalse(self.db.in_transaction)
                        self.assertEqual(json.loads(row["route"]),dict(json.loads(original),edition_busy=tick+1))
                if case=="lost":
                    self.assertEqual((len(calls),len(snapshots),row["state"]),(3,1,"done"))
                    self.assertEqual(self.states(),[("waiting","概要")])
                else:
                    self.assertEqual((len(snapshots),self.states()),(0,[]))
                    self.assertEqual(len(calls),3 if case=="persistent" else 1)
                    detail="api.operation_failed" if case=="persistent" else "api.plan_rejected"
                    self.assertEqual(tuple(row),("failed",detail,None))

    def edition_store(self,snapshots,*,reject=False):
        # Synthetic ordinary create can replace. Native if_absent returns the pinned conflict.
        def request(key,user,route,data=None,**kw):
            if route in ("content/write","content/batch-write"):
                op=data if route=="content/write" else data["operations"][0]
                uri=op["uri"]
                if snapshots and (op.get("if_absent") or reject):
                    error=dict(code="CONFLICT",message="Target already exists: "+uri)
                    raw=json.dumps(dict(status="error",error=error)).encode()
                    raise HTTPError(viking.SERVICE+"/api/v1/"+route,409,"Conflict",{},io.BytesIO(raw))
                snapshots.append(op)
                result=dict(uri=uri,root_uri=viking.LIBRARY,created=[uri],updated=[],unchanged=[],vector_status="complete")
            else:
                old=snapshots[-1]
                self.assertEqual(kw["uri"],old["uri"])
                result={"content/read":old["content"],"fs/attrs":{"attrs":{"tags":old["tags"][::-1]}},
                        "acl":dict(acl_mode=old["acl"]["acl_mode"],effective_entries=old["acl"]["entries"])}[route]
            return dict(result=result)
        return request

    def test_edition_existing_delivery_cannot_be_adopted_or_replaced(self):
        record=dict(id="abc",name="流域",issue="source")
        route=dict(author="dot",agent=self.member,lang="zh")
        answer="概要\n---\n原文"
        day=dt.date(2026,5,31)
        snapshots=[]
        with patch.object(viking,"vault"),patch.object(viking,"request",self.edition_store(snapshots)):
            plans.paper(record,route,answer,day)
        old,=snapshots
        for label,r,a,text,existing,reject in [
            ("foreign",record,route,answer,dict(old,tags=[]),True),
            ("old",record,route,answer,dict(old,tags=old["tags"][:5]),True),
            ("issue",dict(record,issue="other"),route,answer,old,True),
            ("agent",record,dict(route,agent="other"),answer,old,True),
            ("digest",record,route,"另一概要\n---\n原文",old,True),
            ("shared",record,route,answer,dict(old,acl=viking.SHARED),True),
            ("changed",record,route,answer,dict(old,content="另稿"),False),
            ("same name",record,route,answer,dict(old,tags=["kind=knowledge"]),False)]:
            store=[existing]
            with self.subTest(label=label),patch.object(viking,"vault"),patch.object(viking,"request",self.edition_store(store,reject=reject)):
                with self.assertRaisesRegex(studio.Issue,"api.knowledge_exists"):
                    plans.paper(r,a,text,day)
                self.assertEqual(store,[existing])


    def test_native_compile_projection(self):
        import synthesis
        daily=dict(synthesis.job_spec("analysis"),auto_update=True,update_schedule={"frequency":"daily"},
                   next_triggered_slot="2026-09-01T03:00:00+08:00",last_run_time=1798314661.73)
        stopped=dict(synthesis.job_spec("graph"),auto_update=False,update_schedule={"frequency":"weekly"})
        none=dict(synthesis.job_spec("wiki"),auto_update=False)
        foreign=dict(daily,compile_name="private")
        def ov(route,**params):
            self.assertEqual(route,"compile/configs")
            return {"configs":[daily,foreign,stopped,none]}
        jobs=synthesis.schedules(ov)
        with patch.object(plans,"control",side_effect=AssertionError("second trigger")):
            rows=plans.page_of_jobs(self.db,jobs,{})
        self.assertEqual(rows["total"],2)
        first,second=rows["jobs"]
        self.assertEqual((first["id"],first["next"],first["last"]),("compile:analysis",daily["next_triggered_slot"],1798314661730))
        self.assertEqual((second["state"],second["next"]),("paused",None))
        self.assertEqual(second["target"]["frequency"],"weekly")
        daily["to"]="viking://resources/elsewhere"
        self.assertRaises(studio.Issue,synthesis.schedules,ov)

    def test_native_review_to_publication(self):
        route=dict(kind="agent",notify=plans.notification(self.db),edition=True,agent=self.member,partners=[],lang="zh")
        uid=str(uuid.uuid4())
        plans.enqueue(self.db,"abc","流域",route,instant="2026-05-30T16:01:00Z",prompt="资料")
        self.db.execute("UPDATE occurrences SET state='assigned',issue=?",(uid,))
        outcome={"status":"in_review","agent":self.member,"messages":[{"agent":self.member,"body":"审核中"}]}
        with patch.object(locker,"vault"), patch.object(portal,"work") as index, \
             patch.object(portal,"details",return_value=outcome) as full,patch.object(viking,"Client") as client:
            def run(status,expected):
                outcome["status"]=status
                index.return_value=[{"id":uid,"status":status}]
                plans.process(self.db)
                self.assertEqual(plans.receipt_rows(self.db,{"kind":"agent"})["items"][0]["state"],expected)
                self.assertEqual(plans.receipt_rows(self.db,{"kind":"backup"})["total"],0)
            client().return_value=dict(root_uri=viking.LIBRARY,created=[viking.LIBRARY+"/edition-abc.md"],
                                       updated=[],unchanged=[],vector_status="complete")
            run("in_review","in_review")
            run("in_review","in_review")
            run("in_progress","assigned")
            self.assertEqual(full.call_count,1)
            self.assertEqual(index.call_args.kwargs["ids"],uid)
            self.assertEqual(self.states(),[])
            outcome["messages"][0]["body"]="请提供图纸"
            run("blocked","blocked")
            run("blocked","blocked")
            self.assertEqual(full.call_count,2)
            self.assertEqual(self.states(),[("waiting","请提供图纸")])
            outcome["messages"][0]["body"]="原文 73\n---\n研究完成。"
            run("done","done")
            run("done","done")
            self.assertEqual(full.call_count,3)
            self.assertEqual(self.states(),[("waiting","请提供图纸"),("waiting","原文 73")])
            self.assertEqual(client().call_count,1)
            self.assertIsNone(self.db.execute("SELECT route FROM occurrences").fetchone()[0])

    def test_slow_export_cannot_hold_the_assignment_queue(self):
        plans.enqueue(self.db,"snap","",dict(kind="backup",scopes=["knowledge"]))
        plans.enqueue(self.db,"study","A",dict(kind="agent",agent=self.member,partners=[],lang="en",edition=False),prompt="Test")
        reply=dict(id=str(uuid.uuid4()),companyId="lab",assigneeAgentId=self.member,createdByAgentId="author",title="A",description="Test")
        def snapshot(_db,_id,_scopes):
            # A second worker is able to consume a study while this export runs.
            plans.process(self.db,"agent")
            self.assertEqual(self.db.execute("SELECT state FROM occurrences WHERE id='snap'").fetchone()[0],"working")
            self.assertEqual(self.db.execute("SELECT state FROM occurrences WHERE id='study'").fetchone()[0],"assigned")
        with patch.object(parcels,"build",side_effect=snapshot) as build, \
             patch.object(plans,"options",return_value=[dict(id=self.member,name="A")]), \
             patch.object(locker,"vault",return_value=dict(company="lab",agent="author")), patch.object(plans.desktop,"pc",return_value=reply) as issue, \
             patch.object(portal,"work",return_value=[dict(id=reply["id"],status="in_progress")]):
            plans.process(self.db,"backup")
            build.assert_called_once()
            issue.assert_called_once()
            self.assertEqual(self.db.execute("SELECT state FROM occurrences WHERE id='snap'").fetchone()[0],"working")

    def test_ambiguous_creation_never_reposts(self):
        route=dict(kind="agent",edition=False,agent=self.member,partners=[],lang="en")
        plans.enqueue(self.db,"abc","A",route,prompt="Test")
        with patch.object(locker,'vault'),patch.object(plans,'options',return_value=[dict(id=self.member,name="A")]), \
             patch.object(plans.desktop,"pc",side_effect=TimeoutError()) as post:
            plans.process(self.db)
            plans.process(self.db)
            self.assertEqual(post.call_count,1)
            self.assertEqual(tuple(self.db.execute("SELECT state,route,payload FROM occurrences").fetchone()),("unconfirmed",None,None))

    def add(self,name="first"):
        return delivery.enqueue(self.db,name,delivery.address(self.db),name)

    def states(self):
        return [tuple(r) for r in self.db.execute("SELECT state,text FROM forwards ORDER BY rowid")]

    def test_no_context_and_change_of_receiver(self):
        self.read.return_value=""
        self.add()
        with patch.object(studio,"handle") as send:
            delivery.flush(self.db)
            self.assertEqual(self.states(),[('contact','first')])
            self.cfg['bindings']['weixin']='new-receiver'
            self.read.return_value="changed"
            delivery.flush(self.db)
            self.assertEqual(self.states(),[('detached',None)])
            send.assert_not_called()

    def test_explicit_expiry_then_merge_exactly_once(self):
        self.add()
        self.add("second")
        with patch.object(studio,"handle",side_effect=[studio.Issue("api.wx_first"),{"ok":True}]) as send:
            delivery.flush(self.db)
            delivery.flush(self.db)
            self.assertEqual(send.call_count,1)
            self.assertEqual(self.states(),[('contact','first'),('contact','second')])
            self.read.return_value="new-inbound"
            delivery.flush(self.db)
            delivery.flush(self.db)
            self.assertEqual(send.call_count,2)
            self.assertEqual(send.call_args.args[-1]["text"],"first\n\n----\n\nsecond")
            self.assertEqual(self.states(),[('sent',None),('sent',None)])
            self.add()
            delivery.flush(self.db)
            self.assertEqual(send.call_count,2)

    def test_partial_resume_survives_restart_and_preserves_the_original_batch(self):
        self.add("long")
        cursor={"digest":"same-split","sent":["p1"],"tail":["p2","p3"]}
        with patch.object(studio,"handle",side_effect=[{"ok":False,"resume":cursor},{"ok":True},{"ok":True}]) as send:
            delivery.flush(self.db)
            delivery.recover(self.db)
            self.add("later")
            delivery.flush(self.db)
            self.assertEqual(send.call_count,1)
            self.read.return_value="new-context"
            delivery.flush(self.db)
            self.assertEqual(send.call_args.args[-1]["_resume"],cursor)
            self.assertEqual(send.call_args.args[-1]["text"],"long")
            self.assertEqual(self.states(),[("sent",None),("contact","later")])
            delivery.flush(self.db)
            self.assertNotIn("_resume",send.call_args.args[-1])
            self.assertEqual(self.states(),[("sent",None),("sent",None)])
            self.assertEqual(self.db.execute("SELECT count(resume) FROM forwards").fetchone()[0],0)

    def test_resume_invalidated_by_rebinding(self):
        self.add("report")
        with patch.object(studio,"handle",return_value={"ok":False,"resume":{"tail":["p2"]}}) as send:
            delivery.flush(self.db)
            self.cfg["bindings"]["weixin"]="other"
            self.read.return_value="new-context"
            delivery.flush(self.db)
            self.assertEqual(send.call_count,1)
            self.assertEqual(self.states(),[("detached",None)])
            self.assertIsNone(self.db.execute("SELECT resume FROM forwards").fetchone()[0])

    def test_later_results_wait_for_new_context(self):
        self.add()
        with patch.object(studio,"handle",side_effect=[studio.Issue("api.wx_first"),{"ok":True}]) as send:
            delivery.flush(self.db)
            self.add("second")
            delivery.flush(self.db)
            self.assertEqual(send.call_count,1)
            self.assertEqual(self.states(),[("contact","first"),("contact","second")])
            self.read.return_value="fresh"
            delivery.flush(self.db)
            self.assertEqual(send.call_count,2)
            self.assertEqual(send.call_args.args[-1]["text"],"first\n\n----\n\nsecond")

    def test_rebind_during_delivery(self):
        self.add()
        new=dict(self.cfg,channels={"weixin":"new"},bindings={"weixin":"peer-b"})
        self.config.side_effect=[self.cfg,self.cfg,self.cfg,new]
        with patch.object(studio,"write") as write:
            delivery.flush(self.db)
            self.assertEqual(self.states(),[("detached",None)])
            write.assert_not_called()

    def test_inconclusive_result_and_restart(self):
        self.add()
        with patch.object(studio,"handle",side_effect=studio.Issue("api.delivery")) as send:
            delivery.flush(self.db)
            self.add("second")
            self.db.execute("UPDATE forwards SET state='sending' WHERE state='waiting'")
            delivery.recover(self.db)
            delivery.flush(self.db)
            self.assertEqual(self.states(),[('unconfirmed',None),('unconfirmed',None)])
            self.assertEqual(send.call_count,1)

    def test_restart_keeps_next_fire_but_never_repeats_interrupted_export(self):
        ref=uuid.uuid4().hex
        self.db.execute("INSERT INTO plan_routes(ref,job,route) VALUES(?,?,?)",
                        (ref,"job",json.dumps(dict(kind="backup",scopes=["settings"],_proof=plans.proof("Copy","","0 0 * * *")))))
        first=dict(instant="2026-06-01T00:00:00+08:00",execution="one",name="Copy",prompt="",schedule=dict(expr="0 0 * * *"))
        second=dict(first,instant="2026-06-02T00:00:00+08:00",execution="two")
        with patch.object(plans,"control",return_value=first) as check:
            plans.fire(self.db,ref)
            check.return_value=second
            plans.fire(self.db,ref)
            with patch.object(parcels,"build",side_effect=SystemExit),self.assertRaises(SystemExit):
                plans.process(self.db,"backup")
            self.db.rollback()
            with patch.object(plans.threading.Thread,"start"),patch("parcels.recover",create=True):
                plans.launch(lambda:self.db)
            check.return_value=dict(first,instant="2026-05-31T16:00:00Z",execution="retry")
            self.assertTrue(plans.fire(self.db,ref)["duplicate"])
        row=self.db.execute("SELECT state,detail,route,payload FROM occurrences WHERE execution='one'").fetchone()
        self.assertEqual(tuple(row),("unconfirmed","api.plan_restart",None,None))
        uid=self.db.execute("SELECT id FROM occurrences WHERE execution='two'").fetchone()[0]
        with patch.object(parcels,"build") as build:
            plans.process(self.db,"backup")
            plans.process(self.db,"backup")
            build.assert_called_once_with(self.db,uid,["settings"])

    def test_restart_after_send_before_receipt_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"queue.sqlite"
            route=delivery.address(self.db)
            with closing(sqlite3.connect(path)) as db:
                delivery.enqueue(db,"first",route,"first")
                delivery.enqueue(db,"second",route,"second")
                def interrupted(*args):
                    # Another producer commits while this batch is in flight.
                    with closing(sqlite3.connect(path,timeout=0)) as other:
                        delivery.enqueue(other,"later",route,"later")
                        other.commit()
                    db.close()  # The receiver got the batch, but the receipt cannot be saved.
                    return {"ok":True}
                with patch.object(studio,"handle",side_effect=interrupted) as send:
                    with self.assertRaises(sqlite3.ProgrammingError):
                        delivery.flush(db)
                    self.assertEqual(send.call_args.args[-1]["text"],"first\n\n----\n\nsecond")
            with closing(sqlite3.connect(path)) as db:
                delivery.recover(db)
                delivery.enqueue(db,"first",route,"first")
                with patch.object(studio,"handle",return_value={"ok":True}) as send:
                    for _ in range(2):
                        delivery.flush(db)
                        delivery.recover(db)
                    send.assert_called_once()
                    self.assertEqual(send.call_args.args[-1]["text"],"later")
                rows=db.execute("SELECT state,text FROM forwards ORDER BY rowid").fetchall()
                self.assertEqual(rows,[("unconfirmed",None),("unconfirmed",None),("sent",None)])

    def test_remove_only_one_completed_server_copy(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(app,"STATE",Path(folder)):
            a,b="a"*32,"b"*32
            data=b"sample"
            checksum=hashlib.sha256(data).hexdigest()
            for uid in (a,b):
                plans.enqueue(self.db,uid,"",dict(kind="backup",scopes=["settings"]))
                parcels.location(uid).write_bytes(data)
            def discard(uid,stamp=checksum):
                return plans.handle(self.db,"discard",dict(id=uid,checksum=stamp))
            self.assertRaises(studio.Issue,discard,a)
            self.db.execute("UPDATE occurrences SET state='done',bytes=?,checksum=?",(len(data),checksum))
            self.assertRaises(studio.Issue,discard,a,"wrong")
            self.assertRaises(studio.Issue,discard,"../"+a)
            saved=b"".join(parcels.download(self.db,dict(id=a)))
            discard(a)
            self.assertFalse(parcels.location(a).exists())
            self.assertRaises(studio.Issue,parcels.download,self.db,dict(id=a))
            self.assertEqual(saved,data)
            self.assertEqual(b"".join(parcels.download(self.db,dict(id=b))),data)
            rows={r["id"]:r for r in plans.receipt_rows(self.db,dict(kind="backup"))["items"]}
            self.assertFalse(rows[a]["copyAvailable"])
            self.assertTrue(rows[b]["copyAvailable"])
            self.assertEqual((rows[a]["state"],rows[a]["checksum"]),("done",checksum))
            if sys.platform!="win32":
                opened=parcels.download(self.db,dict(id=b))
                discard(b)
                self.assertEqual(b"".join(opened),data)

    def test_only_ready_bundles(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(app,"STATE",Path(folder)):
            uid="a"*32
            data=b"sample"
            stamp=int(time.time())
            plans.enqueue(self.db,uid,'',dict(kind='backup',scopes=['settings']))
            path=parcels.location(uid)
            path.write_bytes(data)
            self.assertRaises(studio.Issue,parcels.download,self.db,dict(id=uid))
            self.db.execute("UPDATE occurrences SET state='done',bytes=?,checksum=?,created=?",
                   (len(data),hashlib.sha256(data).hexdigest(),stamp))
            self.assertEqual(b"".join(parcels.download(self.db,dict(id=uid))),data)
            path.write_bytes(b"sampLe")
            self.assertRaises(studio.Issue,parcels.download,self.db,dict(id=uid))
            path.write_bytes(b"cut")
            self.assertRaises(studio.Issue,parcels.download,self.db,dict(id=uid))
            self.assertRaises(studio.Issue,parcels.location,"../not-an-id")


if __name__=="__main__":unittest.main()
