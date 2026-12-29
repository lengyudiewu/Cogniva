"""Offline replay at the Hermes, Paperclip and notification boundaries."""
import json, sqlite3, sys, time, unittest, uuid
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import app, autolearn, delivery, plans, portal, studio, synthesis

class Boundaries(unittest.TestCase):
    def setUp(self):
        self.db=db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        db.executescript("CREATE TABLE owner(id,zone); INSERT INTO owner VALUES(1,'UTC');")
        plans.schema(db)
        delivery.schema(db)
        self.cfg=dict(active=True,model=True,autoLearning="first",knowledge="mock",
                      notify="weixin",bindings={"weixin":"first"})
        for target,attr,value in [(studio,"config",self.cfg),(studio,"report",dict(online=True)),
                                  (plans,"options",[dict(id=i,name=i) for i in "AB"]),
                                  (portal,"identities",({},None)),(plans.locker,"vault",dict(company="fixture",agent="author"))]:
            p=patch.object(target,attr,return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.issue=str(uuid.uuid4())
        self.ref=uuid.uuid4().hex
        self.req=dict(op="create",request=self.ref,kind="agent",agent="A",name="Same",
                      prompt="First",time="09:00",repeat="daily")
        self.job=None
        self.lose=True
        p=patch.object(plans,"control",side_effect=self.native)
        p.start()
        self.addCleanup(p.stop)

    def native(self,op,**fields):
        if op=="list":return dict(jobs=[dict(self.job)] if self.job else [])
        if op=="check":
            return dict(self.job,execution="fire",instant=portal.utc(time.time()))
        if op=="get":return dict(self.job)
        if op=="edit" or not self.job:
            self.job=dict(id="one",ref=fields["ref"],state="scheduled",name=fields["name"],
                          prompt=fields["prompt"],schedule=dict(kind="cron",expr=fields["expression"]))
        if self.lose:raise studio.Issue("api.plan_slow")
        return dict(self.job)

    def row(self,uid="one"):
        return self.db.execute("SELECT * FROM occurrences WHERE id=?",(uid,)).fetchone()

    def test_lost_create_response_changed_input(self):
        with self.assertRaises(studio.Issue):plans.change(self.db,self.req)
        self.db.rollback()
        self.lose=False
        with self.assertRaises(studio.Issue):plans.change(self.db,self.req|dict(agent="B",time="10:00",prompt="Second"))
        self.assertEqual(plans.change(self.db,self.req)["id"],"one")
        with self.assertRaises(studio.Issue):plans.change(self.db,self.req|dict(agent="B"))
        plans.fire(self.db,self.ref)
        row=self.db.execute("SELECT * FROM occurrences").fetchone()
        self.assertEqual((row["payload"],json.loads(row["route"])["agent"]),("First","A"))

    def test_lost_edit_before_fire(self):
        self.lose=False
        plans.handle(self.db,"update",self.req)
        self.lose=True
        with self.assertRaises(studio.Issue):
            plans.change(self.db,self.req|dict(op="edit",id="one",agent="B",prompt="Second",request=uuid.uuid4().hex))
        self.db.rollback()
        plans.fire(self.db,self.ref)
        row=self.db.execute("SELECT * FROM occurrences").fetchone()
        self.assertEqual((row["payload"],json.loads(row["route"])["agent"]),("Second","B"))

    def test_unknown_native_change_stops_dispatch(self):
        self.lose=False
        plans.handle(self.db,"update",self.req)
        self.job["prompt"]="Different"
        with self.assertRaises(studio.Issue):plans.fire(self.db,self.ref)

    def test_manual_replay_cannot_change_scope(self):
        data=dict(request=self.ref,scopes="settings")
        plans.handle(self.db,"backup",data)
        with self.assertRaises(studio.Issue):plans.handle(self.db,"backup",data|dict(scopes="history"))

    def dispatch(self,uid="one",prompt="This time only",**overrides):
        route,_=plans.spec(self.db,self.req)
        plans.enqueue(self.db,uid,"Same",route,prompt=prompt)
        result=dict(id=self.issue,companyId="fixture",assigneeAgentId="A",createdByAgentId="author",
                    title="Same",description=prompt,status="todo",parentId=None)|overrides
        with patch.object(plans.desktop,"pc",return_value=result) as pc:
            plans.dispatch(self.db,self.row(uid))
        return pc.call_args.args[2]

    def test_new_occurrence_cannot_adopt_another_result(self):
        first=self.dispatch()
        for i,change in enumerate([{},dict(id=str(uuid.uuid4()),deduplicated=True),dict(id=str(uuid.uuid4()),companyId="other"),
                                   dict(id=str(uuid.uuid4()),assigneeAgentId="B")]):
            with self.subTest(change=change),self.assertRaises(studio.Issue):
                self.dispatch(str(i),"different",**change)
        second=self.dispatch("new",id=str(uuid.uuid4()))
        self.assertNotEqual(first["idempotencyKey"],second["idempotencyKey"])
        self.assertTrue(first["allowDuplicate"])

    def test_unrelated_assignment_receipts_are_never_accepted(self):
        self.db.execute("CREATE TABLE jobs(issue,origin)")
        occupied=str(uuid.uuid4())
        self.db.execute("INSERT INTO jobs VALUES(?,'web')",(occupied,))
        for i,bad in enumerate([dict(createdByAgentId="other"),dict(title="Other"),dict(description="Other"),
                                dict(parentId="other"),dict(id="malformed"),dict(deletedAt="yesterday"),dict(id=occupied)]):
            with self.subTest(bad=bad),self.assertRaises(studio.Issue):
                self.dispatch(str(i),**bad)
        self.assertFalse(self.db.execute("SELECT 1 FROM occurrences WHERE issue IS NOT NULL").fetchone())

    def collect(self,status,body,lag=0):
        now=time.time()
        msg=dict(body=body,agent="A",at=portal.utc(now-lag))
        info=dict(status=status,agent="A",messages=[msg],at=portal.utc(now),finished=portal.utc(now))
        with patch.object(portal,"details",return_value=info):
            plans.collect(self.db,self.row(),dict(company="fixture"))

    def test_late_reply_and_exclusion_after_dispatch(self):
        self.dispatch()
        self.assertIsNone(self.row()["payload"])
        with patch.object(autolearn,"submit") as learn:
            self.collect("blocked","progress",30)
            self.collect("done","progress",30)
            self.assertNotEqual(self.row()["state"],"done")
            self.collect("done","final")
            self.assertEqual(self.row()["state"],"done")
            learn.assert_not_called()

    def test_explicit_exclusion_without_blockage(self):
        self.dispatch(prompt="仅这次使用")
        with patch.object(autolearn,"submit") as learn:
            self.collect("done","final")
            learn.assert_not_called()

    def test_no_implicit_notification(self):
        self.dispatch(prompt="ordinary")
        self.assertFalse(json.loads(self.row()["route"])["destination"])
        with patch.object(autolearn,"submit") as learn:
            self.collect("done","final")
            learn.assert_called_once()

    def test_list_reads_sources_concurrently_and_retries_failed_history(self):
        import threading
        barrier=threading.Barrier(3,timeout=4)
        def native(op):
            self.assertEqual(op,"list")
            barrier.wait()
            return {"jobs":[]}
        def health(cfg):
            barrier.wait()
            return {"online":True}
        def ov(op,**kw):
            if op=="compile/configs":
                barrier.wait()
                return dict(configs=[dict(synthesis.job_spec("analysis"),
                    update_schedule=dict(frequency="daily"),auto_update=True)])
            if failed:raise OSError()
            return dict(runs=[dict(task_id="test",status="running",created_at=1)])
        with patch.object(plans.locker,"read",return_value=True),patch.object(plans,"control",native), \
             patch.object(studio,"report",health),patch.object(plans.viking,"Client",return_value=ov):
            for failed in (True,False):
                result=plans.handle(self.db,"list",{})
                self.assertTrue(result["ready"])
                self.assertEqual(result["limited"],failed)
                row,=result["jobs"]
                self.assertEqual(row.get("unconfirmed",False),failed)
                self.assertEqual(row.get("busy",False),not failed)

    def test_native_failure_does_not_hide_compile(self):
        job=dict(id="compile:one",target=dict(kind="compile"),state="scheduled")
        with patch.object(plans.locker,"read",return_value=True),patch.object(plans,"control",side_effect=OSError),\
             patch.object(plans.viking,"Client"),patch.object(synthesis,"schedules",return_value=[job]):
            result=plans.handle(self.db,"list",{})
        self.assertEqual(result["jobs"],[job])
        self.assertTrue(result["limited"])

    def test_one_changed_native_schedule_does_not_hide_others(self):
        job=dict(id="compile:one",target=dict(kind="compile",source="one"),state="scheduled")
        def schedules(client,*,skip_drift,drifted):
            self.assertTrue(skip_drift)
            drifted.append("two")
            return [job]
        with patch.object(plans.locker,"read",return_value=True),patch.object(plans,"control",side_effect=OSError),\
             patch.object(plans.viking,"Client"),patch.object(synthesis,"schedules",schedules),\
             patch.object(synthesis,"job_spec",return_value={}),patch.object(synthesis,"history",return_value=[]):
            result=plans.handle(self.db,"list",{})
        self.assertEqual(result["jobs"],[job])
        self.assertIn("OpenViking",result["unavailable"])

    def test_reconcile_on_list_and_resolve(self):
        with self.assertRaises(studio.Issue):plans.change(self.db,self.req)
        self.db.rollback()
        with patch.object(plans.locker,"read",return_value=False):
            result=plans.handle(self.db,"list",{})
        job=result["jobs"][0]
        self.assertEqual(job["target"]["agent"],"A")
        self.assertEqual(result["unavailable"],["OpenViking"])
        self.assertTrue(plans.handle(self.db,"resolve",self.req)["saved"])
        self.assertNotIn("_proof",job["target"])

    def test_stale_tab_cannot_overwrite_new_target_or_trigger(self):
        self.lose=False
        plans.handle(self.db,"update",self.req)
        first=plans.data_for(self.db,dict(self.job))["revision"]
        req=self.req|dict(request=uuid.uuid4().hex,op="edit",agent="B",id="one",revision=first)
        plans.handle(self.db,"update",req)
        self.assertEqual(plans.handle(self.db,"update",req)["id"],"one")
        with self.assertRaises(studio.Issue):
            plans.handle(self.db,"update",req|dict(request=uuid.uuid4().hex,agent="A"))
        with self.assertRaises(studio.Issue):
            plans.handle(self.db,"update",dict(id="one",op="trigger",revision=first,request=uuid.uuid4().hex))

    def test_failed_edit_does_not_disable_previous_plan(self):
        self.lose=False
        plans.handle(self.db,"update",self.req)
        req=self.req|dict(request=uuid.uuid4().hex,op="edit",agent="B",prompt="Other",id="one")
        with patch.object(plans,"control",side_effect=[dict(self.job),studio.Issue("api.plan_busy")]):
            with self.assertRaises(studio.Issue):plans.handle(self.db,"update",req)
        self.db.rollback()
        plans.fire(self.db,self.ref)
        row=self.db.execute("SELECT route FROM occurrences").fetchone()
        self.assertEqual(json.loads(row[0])["agent"],"A")

    def test_new_target_requires_new_decision(self):
        req=self.req|dict(notify=plans.notification(self.db))
        route,_=plans.spec(self.db,req)
        plans.enqueue(self.db,"one","Same",route,prompt="first")
        self.assertEqual(json.loads(self.row()["route"])["destination"],"weixin:first")
        self.cfg["bindings"]["weixin"]="second"
        plans.enqueue(self.db,"next","Same",route,prompt="second")
        self.assertEqual(json.loads(self.row("next")["route"])["destination"],"")
        with self.assertRaises(studio.Issue):plans.spec(self.db,req)
        with self.assertRaises(studio.Issue):plans.spec(self.db,self.req|dict(zone="Asia/Shanghai"))

    def test_native_summary_replaces_old_comment(self):
        uid=str(uuid.uuid4())
        self.dispatch(prompt="ordinary",id=uid)
        now=portal.utc(time.time())
        info=dict(id=uid,status="done",agent="A",finished=now,at=now,
                  messages=[dict(agent="A",body="progress",at=portal.utc(time.time()-30))])
        with patch.object(portal,"details",return_value=info),patch.object(portal.cloud,"run_reply",
             return_value=dict(body="summary",at=now)) as read,patch.object(autolearn,"submit") as submit:
            plans.collect(self.db,self.row(),dict(company="fixture"))
            self.assertEqual(read.call_args.args[1]["id"],uid)
            self.assertEqual(submit.call_args.args[-1],"summary")

    def test_unconfirmed_and_delayed_blocked(self):
        self.dispatch()
        index=[dict(id=self.issue,status="blocked")]
        data=dict(status="blocked",agent="A",messages=[],at=portal.utc(time.time()))
        with patch.object(portal,"work",return_value=index),patch.object(portal,"details",return_value=data):
            plans.process(self.db)
            self.assertEqual(self.row()["state"],"blocked")
            data["messages"]=[dict(agent="A",body="need input",at=data["at"])]
            plans.process(self.db)
            self.assertIn("progress",json.loads(self.row()["route"]))
            data.update(status="done",at=portal.utc(time.time()-300))
            index[0].update(status="done")
            plans.process(self.db)
            self.assertEqual(self.row()["state"],"unconfirmed")

    def test_weekly_report_retains_type_on_failure(self):
        route,_=plans.spec(self.db,self.req|dict(edition="1",repeat="weekly",week="7"))
        self.assertEqual(plans.edition(plans.dt.date(2026,5,31),"en",route["period"]),"Weekly")
        plans.enqueue(self.db,"one","Report",route,prompt="Study")
        plans.failure(self.db,self.row(),"api.plan_worker")
        self.assertTrue(plans.receipt_rows(self.db,{})["items"][0]["edition"])

    def test_interrupted_script_create_only_reuses_exact_bundle(self):
        import tempfile, plan_native
        with tempfile.TemporaryDirectory() as home,patch.object(plan_native,"HOME",Path(home).resolve()):
            bundle=Path(home)/"bundle"
            bundle.write_bytes(b"pass")
            with patch.object(plan_native,"Path",return_value=bundle):
                path=plan_native.write_script(self.ref)
                self.assertEqual(path,plan_native.write_script(self.ref))
                path.write_bytes(b"changed")
                with self.assertRaises(PermissionError):plan_native.write_script(self.ref)
                self.assertEqual(path.read_bytes(),b"changed")

    def test_restart_recovers_committed_file_before_marking_uncertain(self):
        plans.enqueue(self.db,"one","",dict(kind="backup",scopes=["settings"]))
        self.db.execute("UPDATE occurrences SET state='working'")
        self.db.commit()
        def restore(db):
            self.assertEqual(self.row()["state"],"working")
            db.execute("UPDATE occurrences SET state='done',bytes=1024")
        with patch("parcels.recover",create=True,side_effect=restore) as recover,patch.object(plans.threading.Thread,"start"):
            plans.launch(lambda:self.db)
            recover.assert_called_once_with(self.db)
        self.assertEqual(self.row()["state"],"done")

    def test_recovery_error_keeps_uncertainty_and_worker_never_repeats(self):
        plans.enqueue(self.db,"one","",dict(kind="backup",scopes=["settings"]))
        self.db.execute("UPDATE occurrences SET state='working'")
        self.db.commit()
        with patch("parcels.recover",create=True,side_effect=OSError),patch.object(plans.threading.Thread,"start"):
            plans.launch(lambda:self.db)
        self.assertEqual(self.row()["state"],"unconfirmed")
        plans.enqueue(self.db,"two","",dict(kind="backup",scopes=["settings"]))
        with patch("parcels.build",side_effect=OSError) as build:
            plans.process(self.db,"backup")
            plans.process(self.db,"backup")
            build.assert_called_once()
        self.assertEqual(self.row("two")["state"],"unconfirmed")

    def test_native_adapter_replays_only_original_create(self):
        from types import SimpleNamespace
        import plan_native
        stored=[]
        def create(prompt,expression,**fields):
            row=dict(id="native",prompt=prompt,schedule=dict(kind="cron",expr=expression),enabled=True,**fields)
            stored.append(row)
            return row
        jobs=SimpleNamespace(load_jobs=lambda:stored,create_job=create,get_job=lambda ident:stored[0],
                             effective_job_state=lambda row:"scheduled",is_terminal_job=lambda row:False)
        executions=SimpleNamespace(live_inflight_execution=lambda ident:dict(id="exec",claimed_at=portal.utc(time.time())))
        def rpc(op,**fields):
            result=plan_native.one(dict(op=op,**fields))
            if self.lose:raise studio.Issue("api.plan_slow")
            return result
        with patch.dict(sys.modules,cron=SimpleNamespace(jobs=jobs,executions=executions)), \
             patch.object(plan_native,"write_script",return_value=Path("cogniva-"+self.ref+".py")), \
             patch.object(plans,"control",side_effect=rpc):
            with self.assertRaises(studio.Issue):plans.handle(self.db,"update",self.req)
            self.db.rollback()
            self.lose=False
            with self.assertRaises(studio.Issue):
                plans.handle(self.db,"update",self.req|dict(agent="B",time="10:00",prompt="New"))
            self.assertEqual(plans.handle(self.db,"update",self.req)["id"],"native")
            plans.fire(self.db,self.ref)
        self.assertEqual(len(stored),1)
        row=self.db.execute("SELECT * FROM occurrences").fetchone()
        self.assertEqual((row["payload"],json.loads(row["route"])["agent"]),("First","A"))

    def test_compile_status_and_missing_native_independent(self):
        spec=synthesis.job_spec("analysis")
        def ov(op,**kw):
            if op=="compile/configs":
                return dict(configs=[dict(spec,update_schedule=dict(frequency="daily"),auto_update=True)])
            self.assertEqual(op,"compile/runs")
            return dict(runs=[dict(task_id="compile",status="running",created_at=1)])
        with patch.object(plans.locker,"read",return_value=True),patch.object(plans,"control",side_effect=OSError), \
             patch.object(plans.viking,"Client",return_value=ov):
            result=plans.handle(self.db,"list",dict(filter="busy"))
        self.assertEqual(result["unavailable"],["Hermes"])
        self.assertEqual(result["jobs"][0]["id"],"compile:analysis")
        self.assertTrue(result["jobs"][0]["busy"])

    def test_notice_snapshot_consistent_across_settings_update(self):
        with patch.object(delivery,"address",return_value="feishu:second"):
            context=plans.handle(self.db,"context",{})
        self.assertEqual(context["notify"],plans.key("notify","feishu:second"))
        self.assertEqual(context["channel"],"feishu")

    def test_lost_trigger_reply_after_export_never_repeats(self):
        self.lose=False
        plans.handle(self.db,"update",self.req|dict(kind="backup",scopes="settings"))
        revision=plans.data_for(self.db,dict(self.job))["revision"]
        triggers=[]
        def rpc(op,**args):
            if op=="trigger":
                triggers.append(1)
                return dict(id="one",requested=True)
            if op=="check":
                return dict(self.job,instant=portal.utc(time.time()+len(triggers)),execution=str(len(triggers)))
            return self.native(op,**args)
        with patch.object(plans,"control",side_effect=rpc),patch("parcels.build") as build:
            for number,final in enumerate(("done","unconfirmed"),1):
                data=dict(op="trigger",id="one",revision=revision,request=uuid.uuid4().hex)
                plans.handle(self.db,"update",data)  # lose the browser response
                plans.fire(self.db,self.ref)
                plans.process(self.db,"backup")
                self.db.execute("UPDATE occurrences SET state=? WHERE state='working'",(final,))
                self.db.commit()
                self.assertTrue(plans.handle(self.db,"update",data)["requested"])
                self.assertEqual(len(triggers),number)
                self.assertEqual(build.call_count,number)
                with self.assertRaises(studio.Issue):plans.handle(self.db,"update",data|dict(id="other"))

    def test_lost_native_ack_after_assignment_does_not_retrigger(self):
        self.lose=False
        plans.handle(self.db,"update",self.req)
        revision=plans.data_for(self.db,dict(self.job))["revision"]
        data=dict(op="trigger",id="one",revision=revision,request=uuid.uuid4().hex)
        self.lose=True
        with self.assertRaises(studio.Issue):plans.handle(self.db,"update",data)
        self.db.rollback()
        self.lose=False
        plans.fire(self.db,self.ref)
        with patch.object(plans.desktop,"pc",side_effect=TimeoutError()) as post:
            plans.process(self.db)
            self.assertEqual(self.db.execute("SELECT state FROM occurrences").fetchone()[0],"unconfirmed")
            with self.assertRaisesRegex(studio.Issue,"api.plan_worker"):plans.handle(self.db,"update",data)
            self.assertEqual(sum(c.args[0]=="trigger" for c in plans.control.call_args_list),1)
            post.assert_called_once()

    def test_stale_confirmation_never_mutates_reassigned_plan(self):
        self.lose=False
        plans.handle(self.db,"update",self.req)
        first=plans.data_for(self.db,dict(self.job))["revision"]
        plans.handle(self.db,"update",self.req|dict(op="edit",id="one",agent="B",request=uuid.uuid4().hex))
        for op in ("pause","resume","trigger","remove"):
            for revision in (first,""):
                with self.subTest(op=op,revision=revision),self.assertRaisesRegex(studio.Issue,"api.plan_changed"):
                    plans.handle(self.db,"update",dict(id="one",op=op,revision=revision,request=uuid.uuid4().hex))
        self.assertFalse(any(c.args[0] in ("pause","resume","trigger","remove") for c in plans.control.call_args_list))
        current=plans.data_for(self.db,dict(self.job))["revision"]
        for op in ("pause","resume","remove"):
            plans.handle(self.db,"update",dict(id="one",op=op,revision=current))
        self.assertEqual(self.db.execute("SELECT retired FROM plan_routes").fetchone()[0],1)

    def test_legacy_requires_review_even_when_old_content_looks_unchanged(self):
        self.lose=False
        self.native("create",ref=self.ref,prompt="Old",name="Same",expression="0 9 * * *")
        route=dict(kind="agent",agent="A",partners=[],edition=False,lang="en")
        self.db.execute("INSERT INTO plan_routes(ref,job,route) VALUES(?,?,?)",(self.ref,"one",json.dumps(route)))
        self.db.commit()
        for text,expression in (("Old","0 9 * * *"),("Changed","0 10 * * *")):
            self.job.update(prompt=text,schedule=dict(kind="cron",expr=expression))
            with self.assertRaisesRegex(studio.Issue,"api.plan_unconfirmed"):plans.fire(self.db,self.ref)
            view=plans.data_for(self.db,dict(self.job))
            self.assertTrue(view["needsReview"])
            with self.assertRaises(studio.Issue):
                plans.handle(self.db,"update",dict(op="trigger",id="one",revision=view["revision"],request=uuid.uuid4().hex))
        edit=self.req|dict(op="edit",id="one",prompt="Changed",time="10:00",request=uuid.uuid4().hex)
        with self.assertRaises(studio.Issue):plans.handle(self.db,"update",edit)
        plans.handle(self.db,"update",edit|dict(revision=view["revision"]))
        plans.fire(self.db,self.ref)
        self.assertEqual(self.db.execute("SELECT payload FROM occurrences").fetchone()[0],"Changed")

    def test_cancel_only_retires_unsent_requests_for_help(self):
        uid=str(uuid.uuid4())
        route=dict(kind="agent",agent="A",lang="en",notify=plans.notification(self.db))
        plans.enqueue(self.db,"one","Sample",route,prompt="Work")
        self.db.execute("UPDATE occurrences SET state='assigned',issue=?",(uid,))
        self.db.commit()
        for index,state in enumerate(("waiting","contact","sending","unconfirmed","contact")):
            self.collect("blocked","waiting"+str(index))
            self.db.execute("UPDATE forwards SET state=?,resume=? WHERE id=?",(state,"{}" if index==4 else None,self.row()["notices"]))
            self.db.commit()
        self.collect("cancelled","")
        items=self.db.execute("SELECT state,text FROM forwards ORDER BY rowid").fetchall()
        self.assertEqual([r[0] for r in items],["cancelled","cancelled","sending","unconfirmed","contact"])
        self.assertIsNone(items[0]["text"])
        self.assertIsNone(items[1]["text"])

    def test_verified_run_can_precede_done_without_reusing_earlier_request(self):
        uid=str(uuid.uuid4())
        self.dispatch(id=uid,prompt="ordinary")
        now=time.time()
        request=portal.utc(now-600)
        data=dict(id=uid,agent="A",status="done",finished=portal.utc(now),latestRequest=request,
                  messages=[dict(id=str(uuid.uuid4()),agent="A",body="Native final",at=portal.utc(now-60))])
        with patch.object(portal,"details",return_value=data),patch.object(portal.cloud,"run_reply",return_value=None) as run, \
             patch.object(autolearn,"submit") as learn:
            plans.collect(self.db,self.row(),dict(company="fixture"))
            self.assertEqual(self.row()["state"],"done")
            learn.assert_called_once()
            run.assert_not_called()

    def test_sealed_backup_survives_normal_exceptions(self):
        import parcels,tempfile
        if not hasattr(parcels,"recover"):self.skipTest("requires the A4 export adapter")
        with tempfile.TemporaryDirectory() as home,patch.object(parcels.os,"fchmod",create=True), \
             patch.object(parcels,"preferences") as export,patch.object(plans.threading.Thread,"start"), \
             patch.object(parcels,"location",side_effect=lambda uid:Path(home)/(uid+".zip")):
            for index in (0,1):
                uid=uuid.uuid4().hex
                target=parcels.location(uid)
                plans.enqueue(self.db,uid,"",dict(kind="backup",scopes=["settings"]))
                fault=patch.object(Path,"replace",side_effect=OSError) if not index else patch.object(
                      parcels,"complete",side_effect=sqlite3.OperationalError)
                with fault:plans.process(self.db,"backup")
                self.assertEqual(self.row(uid)["state"],"unconfirmed")
                file=target if index else target.with_suffix(".building")
                original=file.read_bytes()
                with patch.object(parcels,"location",side_effect=OSError):plans.launch(lambda:self.db)
                file.write_bytes(original[:-1]+bytes([original[-1]^1]))
                plans.launch(lambda:self.db)
                self.assertEqual(self.row(uid)["state"],"unconfirmed")
                file.write_bytes(original)
                plans.launch(lambda:self.db)
                self.assertEqual(self.row(uid)["state"],"done")
                self.assertEqual(b"".join(parcels.download(self.db,dict(id=uid))),original)
                plans.process(self.db,"backup")
                self.assertEqual(export.call_count,index+1)

    def test_real_portal_summary_sequence(self):
        if not hasattr(portal.cloud,"instant"):self.skipTest("requires the F3 run adapter")
        for order,(start,end,result) in enumerate([(-200,-60,'done'),(-200,0,'done'),(-200,5,'done'),(-500,5,'assigned')]):
            uid,run=str(uuid.uuid4()),str(uuid.uuid4())
            now=time.time()
            stamp=lambda offset:portal.utc(now+offset)
            issue=dict(id=uid,companyId='fixture',assigneeAgentId='A',status='done',createdAt=stamp(-700),updatedAt=stamp(0),completedAt=stamp(0))
            row=dict(id=run,companyId='fixture',nativeIssueId=uid,agentId='A',status='succeeded',startedAt=stamp(start),finishedAt=stamp(end))
            def service(c,path):
                return {'issues/'+uid:issue,'issues/'+uid+'/comments?order=desc&limit=50':[
                    dict(authorAgentId='A',body='progress',createdAt=stamp(-100)),
                    dict(authorUserId='owner',body='new question',createdAt=stamp(-400))],
                    'issues/'+uid+'/runs?view=recent':[row],
                    'heartbeat-runs/'+run:dict(row,resultJson=dict(result=dict(summary='Verified')))}[path]
            self.dispatch(uid=str(order),prompt='regular',id=uid)
            with patch.object(portal.desktop,'pc',side_effect=service),patch.object(autolearn,'submit') as submit:
                plans.collect(self.db,self.row(str(order)),dict(company='fixture'))
                self.assertEqual(self.row(str(order))['state'],result)
                if result=='done':self.assertEqual(submit.call_args.args[-1],'Verified')
                else:submit.assert_not_called()
