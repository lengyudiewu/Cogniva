"""Offline: same device/issue/run, lost responses and legacy/new handshakes."""
import json,sqlite3,sys,unittest,uuid
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ops"))
import cloud,desktop,team

class Jobs(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        desktop.init(self.db)
        self.key="x"*64
        self.info=dict(roots=[r"D:\Fixture"],machine="test",readOnly=True,team=False)
        self.changes=[]
        self.comments=[]
        self.run_id=str(uuid.uuid4())
        self.issue=dict(id=str(uuid.uuid4()),identifier="COG-1",companyId="lab",assigneeAgentId="worker",createdByAgentId="worker",
                        checkoutRunId=self.run_id,status="in_progress")
        self.problem=None
        for name,fn in [("vault",lambda _:dict(company="lab",agent="worker")),("pc",self.board),
                        ("team_key",lambda k:"fixture")]:
            self.enterContext(patch.object(desktop,name,side_effect=fn))

    def board(self,c,path,data=None,run=None):
        if path=="companies/lab/issues":
            self.assertEqual(data["assigneeAgentId"],"worker")
            return self.issue.copy()
        if path.endswith("/comments?order=desc&limit=20"):return self.comments
        self.assertEqual(path,"issues/"+self.issue["id"])
        if not data:return self.issue.copy()
        self.assertEqual(run,self.run_id)
        self.changes.append(data)
        if self.problem=="before":raise TimeoutError()
        if self.problem=="conflict":raise desktop.HTTPError("fixture",409,"conflict",{},None)
        if self.problem=="race":
            self.assertEqual(self.poll(),dict(syncing=self.jid))
        self.issue["status"]=data["status"]
        row=dict(issueId=self.issue["id"],companyId="lab",createdByRunId=run,body=data["comment"],authorAgentId="worker")
        self.comments.append(row)
        if self.problem=="after":raise TimeoutError()
        return dict(self.issue,comment=row)

    def poll(self,**kw):
        with self.db:return desktop.poll(self.db,self.info|kw,self.key)
    def action(self,name,**kw):
        with self.db:return desktop.handle(self.db,name,kw)
    def pair(self):
        request=self.poll(join=True)
        self.action("approve",**request)
    def queue(self):
        self.pair()
        self.jid=self.action("send",root=self.info["roots"][0] if self.info["roots"]!=["*"] else ":recent",prompt="sample")["id"]
        with self.db:self.db.execute("update jobs set state='queued',run=? where id=?",(self.run_id,self.jid))
        return self.poll()["job"]
    def start(self):
        self.queue()
        self.assertEqual(self.poll(accepted=self.jid),dict(busy=self.jid))
        self.result=dict(id=self.jid,state="done",thread="thread",turn="turn",text="answer")
    def due(self):
        with self.db:self.db.execute("update job_receipts set retry=0")
    def blocked(self):
        with self.assertRaisesRegex(desktop.Problem,"api.wait_task"):self.action("forget",code=desktop.device(self.db)["code"])

    def test_stale_browser_cannot_revoke_new_pair(self):
        self.pair()
        old=self.action("status")["device"]["code"]
        self.action("forget",code=old)
        self.pair()
        new=self.action("status")["device"]["code"]
        self.assertNotEqual(old,new)
        for data in [{},{"code":""},{"code":old}]:
            with self.assertRaisesRegex(desktop.Problem,"api.device_changed"):
                self.action("forget",**data)
        self.assertEqual(self.action("status")["device"]["code"],new)
        self.action("forget",code=new)
        self.assertIsNone(desktop.device(self.db))

    def test_other_pending_request_preserved(self):
        self.pair()
        current=desktop.device(self.db)["code"]
        with self.db:self.db.execute("update desktop set seen=0")
        with self.db:
            other=desktop.poll(self.db,self.info|dict(join=True,machine="B"),"y"*64)
        with self.assertRaisesRegex(desktop.Problem,"api.disconnect"):self.action("approve",**other)
        with self.assertRaisesRegex(desktop.Problem,"api.device_changed"):self.action("forget",code=other["code"])
        self.action("forget",code=current)
        self.assertIsNone(desktop.device(self.db))
        self.assertEqual(self.action("status")["request"]["code"],other["code"])
        self.assertEqual(self.poll(),{"unbound":True})
        self.action("approve",**other)
        with self.assertRaisesRegex(desktop.Problem,"api.device_changed"):self.action("forget",code=current)
        self.assertEqual(self.action("status")["device"]["machine"],"B")

    def test_swap_waits_for_inflight(self):
        self.start()
        with self.db:
            other=desktop.poll(self.db,self.info|dict(join=True,machine="B"),"y"*64)
        self.blocked()
        self.assertEqual(self.action("status")["request"]["code"],other["code"])
        self.assertEqual(self.poll(result=self.result),{"ack":self.jid})
        self.action("forget",code=desktop.device(self.db)["code"])
        self.assertEqual(self.action("status")["request"]["code"],other["code"])

    def test_mode_changes_and_legacy(self):
        first=self.poll(join=True)
        self.assertEqual(self.action("status")["request"]["readOnly"],True)
        next_code=self.poll(join=True,readOnly=False)
        self.assertNotEqual(first["code"],next_code["code"])
        with self.assertRaises(desktop.Problem):self.action("approve",**first)
        self.action("approve",**next_code)
        with self.assertRaisesRegex(desktop.Problem,"api.scope"):self.poll()
        with self.assertRaises(desktop.Problem):self.poll(readOnly=False,team=True)
        with self.assertRaises(desktop.Problem):self.poll(readOnly="false")
        self.assertFalse(self.action("status")["device"]["readOnly"])
        self.action("forget",code=desktop.device(self.db)["code"])
        del self.info["readOnly"]
        self.info["team"]=True
        job=self.queue()
        self.assertNotIn("gateway",job)
        dev=self.action("status")["device"]
        self.assertIsNone(dev["readOnly"])
        self.assertFalse(dev["team"])
        with self.assertRaises(desktop.Problem):self.poll(readOnly=True,team=False)
        self.assertNotIn("job",self.poll())
        self.assertEqual([c["status"] for c in self.changes],["cancelled"])

    def test_single_root_no_catalog(self):
        self.pair()
        self.assertEqual(self.action("status")["device"]["threads"],[])
        with self.assertRaises(desktop.Problem):self.action("send",root=":recent",prompt="x")
        with self.assertRaises(desktop.Problem):self.action("send",root=r"D:\Other",prompt="x")
        self.action("send",prompt="direct")
        self.assertEqual(self.action("status")["tasks"][0]["root"],self.info["roots"][0])
        self.blocked()

    def test_team_opt_in(self):
        self.info.update(roots=["*"],team=True)
        job=self.queue()
        self.assertTrue(self.action("status")["device"]["team"])
        self.assertIn("gateway",job)
        with self.assertRaises(desktop.Problem):self.poll(team=False)
        status=[]
        with patch.object(team,"team_key",return_value="fixture"):
            team.desktop_gateway({"HTTP_AUTHORIZATION":"Bearer fixture"},lambda code,h:status.append(code),lambda:self.db)
        self.assertEqual(status,["401 Unauthorized"])

    def test_gateway_requires_live_work(self):
        self.info.update(roots=["*"],team=True)
        self.start()
        status=[]
        with patch.object(team,"team_key",return_value="fixture"):
            for seen in [desktop.time.time(),0]:
                with self.db:self.db.execute("update desktop set seen=?",(seen,))
                team.desktop_gateway({"HTTP_AUTHORIZATION":"Bearer fixture","REQUEST_METHOD":"GET"},
                                     lambda code,h:status.append(code),lambda:self.db)
        self.assertEqual(status,["405 Method Not Allowed","401 Unauthorized"])

    def test_no_gateway_for_single_root(self):
        self.start()
        status=[]
        with patch.object(team,"team_key",return_value="fixture"):
            team.desktop_gateway({"HTTP_AUTHORIZATION":"Bearer fixture"},lambda code,h:status.append(code),lambda:self.db)
        self.assertEqual(status,["401 Unauthorized"])

    def test_lost_withdrawal_ack_before_next_offer(self):
        self.info.update(roots=["*"],team=True)
        self.pair()
        key=desktop.device(self.db)["fingerprint"]
        self.db.executescript("CREATE TABLE occurrences(id,issue,state)")
        with self.db:
            self.db.execute("INSERT INTO occurrences VALUES('plan',?,'assigned')",(self.issue["id"],))
            self.db.execute("INSERT INTO report_tasks VALUES(?,'plan','worker','model',0)",(self.issue["id"],))
            self.db.execute("""INSERT INTO jobs(id,device,root,thread,kind,prompt,state,origin,model,issue,run,number)
                VALUES('A',?,':recent','','send','task','queued','team','model',?,?,?)""",
                (key,self.issue["id"],self.run_id,self.issue["identifier"]))
        self.assertEqual(self.poll(models=[dict(name="model")])["job"]["id"],"A")
        self.assertEqual(self.poll(accepted="A",models=[]),{"ack":"A"})
        self.assertEqual(self.issue["status"],"cancelled")
        with self.subTest(queue="empty"):
            self.assertEqual(self.poll(accepted="A",result=None),{"ack":"A"})
        with self.db:
            self.db.execute("""INSERT INTO jobs(id,device,root,thread,kind,prompt,state,origin)
                VALUES('B',?,':recent','','send','next','queued','web')""",(key,))
        with self.subTest(queue="B"):
            self.assertEqual(self.poll(accepted="A"),{"ack":"A"})
        self.assertEqual(self.db.execute("SELECT state FROM jobs WHERE id='B'").fetchone()[0],"queued")
        self.assertEqual(self.poll()["job"]["id"],"B")
        self.assertEqual(len(self.changes),1)

    def test_lost_offer_and_busy(self):
        offered=self.queue()
        self.assertEqual(offered,self.poll()["job"])
        self.blocked()
        for _ in range(2):self.assertEqual(self.poll(accepted=self.jid),dict(busy=self.jid))
        self.blocked()
        self.assertNotIn("job",self.poll())
        self.assertEqual(self.changes[0]["status"],"cancelled")
        self.assertNotIn("job",self.poll())

    def test_ack_after_lost_patch_response(self):
        self.start()
        self.problem="after"
        with patch("meter.record") as meter:
            self.result["usage"]={"inputTokens":4}
            self.assertEqual(self.poll(result=self.result),dict(syncing=self.jid))
            self.blocked()
            self.assertEqual(self.action("status")["tasks"][0]["state"],"syncing")
            desktop.init(self.db)
            self.due()
            self.assertEqual(self.poll(result=dict(self.result,text="other")),dict(ack=self.jid))
            self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))
            meter.assert_called_once()
        self.assertEqual(len(self.changes),1)
        self.assertEqual(self.action("status")["tasks"][0]["answer"],"answer")
        self.action("forget",code=desktop.device(self.db)["code"])
        self.assertEqual(self.poll(),{"unbound":True})

    def test_sync_without_local_receipt(self):
        self.start()
        self.problem="before"
        self.assertNotIn("ack",self.poll(result=dict(self.result,state="stopped")))
        self.problem=None
        self.due()
        self.assertEqual(self.poll(),dict(ack=self.jid))
        self.assertEqual(len(self.comments),1)
        self.assertEqual(self.issue["status"],"cancelled")
        self.assertEqual(self.action("status")["tasks"][0]["state"],"stopped")

    def test_rejected_write_is_read_only_on_reconcile(self):
        self.start()
        self.problem="conflict"
        self.assertNotIn("ack",self.poll(result=self.result))
        self.problem=None
        self.due()
        self.assertNotIn("ack",self.poll(result=self.result))
        self.assertEqual(len(self.changes),1)
        self.issue["status"]="done"
        self.comments.append(dict(issueId=self.issue["id"],companyId="lab",createdByRunId=self.run_id,
                                  body="answer",authorAgentId="worker"))
        self.due()
        self.assertEqual(self.poll(),dict(ack=self.jid))
        self.assertEqual(len(self.changes),1)

    def test_missing_legacy_receipt(self):
        self.start()
        with self.db:self.db.execute("update jobs set state='syncing',answer='answer'")
        self.assertNotIn("ack",self.poll())
        self.assertFalse(self.changes)
        with self.assertRaises(desktop.Problem):self.poll(result=dict(self.result,text="other"))
        self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))

    def test_foreign_run_never_closed(self):
        self.start()
        self.issue["checkoutRunId"]="replacement"
        self.assertNotIn("ack",self.poll(result=self.result))
        self.assertFalse(self.changes)
        self.blocked()

    def test_foreign_comment(self):
        self.start()
        self.problem="after"
        self.poll(result=self.result)
        for k in ["issueId","companyId","createdByRunId","authorAgentId","body"]:
            row=self.comments[0]
            old=row[k]
            row[k]="other"
            self.due()
            self.assertNotIn("ack",self.poll())
            row[k]=old
        self.assertEqual(len(self.changes),1)

    def test_no_parallel_write(self):
        self.start()
        self.problem="race"
        self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))
        self.assertEqual(len(self.changes),1)

    def test_followup_blocks_forget(self):
        self.start()
        with self.db:self.db.execute("insert into followups values('f',?,'queue','next','pending',0)",(self.jid,))
        self.poll(result=self.result)
        self.blocked()

    def test_upgrade_and_no_silent_permission_change(self):
        self.db.execute("ALTER TABLE desktop DROP COLUMN mode")
        self.db.execute("DROP TABLE job_receipts")
        with self.db:
            self.db.execute("""insert into desktop(slot,fingerprint,machine,roots,catalog,seen,team)
                values(1,?,'old',?,'[]',?,'yes')""",
                (desktop.hashlib.sha256(self.key.encode()).hexdigest(),json.dumps(["*"]),desktop.time.time()))
        desktop.init(self.db)
        desktop.init(self.db)
        self.info=dict(machine="old",roots=["*"],team=True)
        self.assertTrue(self.poll()["online"])
        self.assertIsNone(self.action("status")["device"]["readOnly"])
        self.assertNotIn("code",desktop.snapshot(self.db,False)["device"])
        with self.assertRaisesRegex(desktop.Problem,"api.scope"):self.poll(readOnly=True)
        with self.assertRaisesRegex(desktop.Problem,"api.scope"):self.poll(team=False)

    def test_restart_with_claimed_write(self):
        self.start()
        self.problem="after"
        self.poll(result=self.result)
        with self.db:self.db.execute("UPDATE job_receipts SET retry=?",(desktop.time.time()+90,))
        new=sqlite3.connect(":memory:")
        self.addCleanup(new.close)
        new.row_factory=sqlite3.Row
        self.db.backup(new)
        self.db=new
        desktop.init(new)
        self.assertEqual(self.poll(),dict(syncing=self.jid))
        with patch.object(desktop.time,"time",return_value=desktop.time.time()+91):
            self.assertEqual(self.poll(),dict(ack=self.jid))
        self.assertEqual(len(self.changes),1)

    def test_hermes_delivery_after_confirm_only(self):
        self.start()
        self.problem="after"
        with self.db:self.db.execute("update jobs set origin='hermes'")
        with patch("delivery.finish") as finish:
            self.poll(result=self.result)
            finish.assert_not_called()
            self.due()
            self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))
            self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))
            finish.assert_called_once_with(self.db,"codex-"+self.jid,"answer")

    def test_same_thread_without_catalog(self):
        self.start()
        self.poll(result=self.result)
        self.assertEqual(self.action("status")["device"]["threads"],[])
        with self.assertRaises(desktop.Problem):
            self.action("send",root=self.info["roots"][0],thread="foreign",prompt="next")
        self.issue.update(id=str(uuid.uuid4()),identifier="COG-2",status="in_progress")
        other=self.action("send",root=self.info["roots"][0],thread="thread",prompt="next")
        self.assertNotEqual(other["id"],self.jid)

    def test_new_mode_requires_busy(self):
        self.queue()
        with self.assertRaisesRegex(desktop.Problem,"api.inactive_task"):
            self.poll(result=dict(id=self.jid,state="done",text="unexpected"))
        self.assertFalse(self.changes)
        self.assertEqual(self.poll(accepted=self.jid),dict(busy=self.jid))

    def test_connected_invite_only_reads(self):
        self.db.executescript("CREATE TABLE external_members(kind TEXT PRIMARY KEY,agent,name);CREATE TABLE grok_route(slot,agent);")
        for provider in ("dot","grok"):
            uid=str(uuid.uuid4())
            self.db.execute("insert into external_members values(?,?,?)",(provider,uid,"test"))
            def call(path,data=None,method=None):
                self.assertTrue(path.endswith(provider+"-binding"))
                self.assertIsNone(data)
                self.assertIsNone(method)
                return dict(binding=dict(id="paired",connected=True),enabled=True,
                            resourceUrl="https://example.invalid/mcp/runner")
            with patch.object(cloud,"ORIGIN","https://example.invalid"),patch.object(cloud,"management",return_value=("companies/lab/",call)),patch.object(cloud.public_site,"active",return_value=""):
                self.assertEqual(cloud.handle(self.db,"invite",dict(provider=provider))["binding"],"paired")

    def test_new_job_defaults_web_hermes_and_resume(self):
        import delivery
        self.pair()
        root=self.info["roots"][0]
        self.poll(models=["a","b"],threads=[dict(root=root,id="t",name="session",status="idle",updated=1)])
        code=desktop.device(self.db)["code"]
        with self.assertRaises(desktop.Problem):self.action("default-model",model="a",code="old")
        self.action("default-model",model="a",code=code)
        self.assertEqual(self.action("status")["device"]["defaultModel"],"a")
        with patch.object(delivery,"address",side_effect=AssertionError("global")), \
             patch.object(delivery,"reply_address",create=True,return_value=""):
            for origin,model,thread,expected in [("web","","","a"),("hermes","","","a"),("web","b","","b"),("hermes","","t","")]:
                self.issue.update(id=str(uuid.uuid4()))
                with self.db:
                    task=desktop.handle(self.db,"send",dict(root=root,thread=thread,prompt="new",model=model),origin)
                    self.assertEqual(self.db.execute("SELECT model FROM jobs WHERE id=?",(task["id"],)).fetchone()[0],expected)
                    self.db.execute("UPDATE jobs SET state='done'")
        self.poll(models=["b"])
        with self.assertRaisesRegex(desktop.Problem,"api.models_changed"):self.action("send",prompt="x")
        self.action("default-model",model="")
        self.assertEqual(self.action("status")["device"]["defaultModel"],"")

    def test_stop_before_busy_and_after_offer(self):
        self.queue()
        self.action("stop",id=self.jid)
        self.assertEqual(self.poll(accepted=self.jid),dict(ack=self.jid))
        self.assertEqual(self.action("status")["tasks"][0]["state"],"stopped")
        self.assertEqual(self.issue["status"],"cancelled")
        self.assertNotIn("job",self.poll())

    def test_native_cancel_before_acceptance(self):
        self.queue()
        self.issue["status"]="cancelled"
        self.assertNotIn("busy",self.poll(accepted=self.jid))
        self.assertNotIn("job",self.poll())
        self.assertFalse(self.changes)

    def test_turn_frozen_missing_or_foreign_receipt(self):
        self.start()
        progress=dict(job=self.jid,root=self.info["roots"][0],thread="thread",turn="turn")
        self.poll(accepted=self.jid,live=progress)
        self.action("followup",id=self.jid,mode="steer",prompt="correction")
        steer=self.poll(accepted=self.jid)["steer"]
        self.poll(accepted=self.jid,live=dict(progress,turn="other",ack=dict(id=steer["id"],ok=True)))
        task=self.action("status")["tasks"][0]
        self.assertEqual(task["turn"],"turn")
        self.assertEqual(task["followups"][0]["state"],"pending")
        for change in [dict(thread=""),dict(turn=""),dict(root=r"E:\Other"),dict(turn="other")]:
            with self.assertRaises(desktop.Problem):self.poll(result=self.result|change)
        self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))

    def test_lost_device_requires_offline_and_current_code(self):
        self.start()
        code=desktop.device(self.db)["code"]
        with self.assertRaises(desktop.Problem):self.action("forget",code=code,abandon="1")
        with self.db:self.db.execute("UPDATE desktop SET seen=0")
        self.blocked()
        with self.assertRaises(desktop.Problem):self.action("forget",code="old",abandon="1")
        self.action("forget",code=code,abandon="1")
        self.assertEqual(self.poll(result=self.result),{"unbound":True})
        self.assertEqual(self.db.execute("SELECT state FROM jobs").fetchone()[0],"failed")

    def test_permanent_conflict_quarantine_then_verify_only(self):
        self.start()
        self.problem="conflict"
        for _ in range(10):
            self.due()
            reply=self.poll(result=self.result)
        self.assertEqual(reply,dict(held=self.jid))
        row=self.action("status")["tasks"][0]
        self.assertTrue(row["canReconcile"] and row["unconfirmed"])
        self.assertFalse(self.action("reconcile",id=self.jid)["confirmed"])
        self.issue["status"]="done"
        self.comments.append(dict(issueId=self.issue["id"],companyId="lab",createdByRunId=self.run_id,
                                  body="answer",authorAgentId="worker"))
        self.assertTrue(self.action("reconcile",id=self.jid)["confirmed"])
        self.assertEqual(len(self.changes),1)
        self.assertEqual(self.action("status")["tasks"][0]["state"],"done")

    def test_lost_database_or_legacy_terminal_never_ack_unknown(self):
        self.start()
        self.assertEqual(self.poll(result=dict(self.result,id="missing")),dict(held="missing"))
        with self.db:self.db.execute("UPDATE jobs SET state='syncing',answer='answer',created=1")
        self.poll()
        self.assertTrue(self.action("status")["tasks"][0]["unconfirmed"])

    def test_assignment_lost_and_late_wake_not_a_team_turn(self):
        self.info.update(roots=["*"],team=True)
        self.pair()
        def lost(c,path,data=None,run=None):
            self.issue.update(data,createdByAgentId="hermes",status="in_progress")
            raise TimeoutError()
        with patch.object(desktop,"pc",side_effect=lost):
            with self.assertRaises(desktop.Problem):self.action("send",prompt="private",root=r"D:\One")
        self.assertTrue(self.action("status")["tasks"][0]["unconfirmed"])
        beat=dict(companyId="lab",agentId="worker",nativeIssueId=self.issue["id"])
        with patch.object(desktop,"pc",side_effect=[beat,self.issue,{}]),patch.object(team,"members",return_value=[dict(id="hermes")]), \
             patch.object(desktop.time,"sleep",side_effect=AssertionError("ran task")):
            desktop.wake(self.db,self.run_id)
        self.assertFalse(self.db.execute("SELECT 1 FROM jobs WHERE origin='team'").fetchone())

    def test_no_merge(self):
        self.pair()
        for bad in [dict(deduplicated=True),dict(companyId="other"),dict(assigneeAgentId="other"),dict(parentId="other")]:
            with patch.object(desktop,"pc",return_value=self.issue|bad):
                with self.assertRaises(desktop.Problem):self.action("send",prompt="x")

    def test_inactive_assignment_recovery_and_exact_old_lookup(self):
        self.pair()
        task=self.action("send",prompt="a")
        with self.db:self.db.execute("UPDATE jobs SET created=1")
        self.poll()
        self.assertTrue(self.action("status")["tasks"][0]["unconfirmed"])
        with self.db:
            self.db.executemany("INSERT INTO jobs(id,device,state,origin,kind,created) VALUES(?,?,'done','web','send',2)",
                                [(str(n),desktop.device(self.db)["fingerprint"]) for n in range(81)])
        self.assertEqual(desktop.handle(self.db,"result",dict(id=task["number"]),"hermes")["id"],task["id"])
        with self.db:self.db.execute("UPDATE jobs SET origin='team' WHERE id=?",(task["id"],))
        with self.assertRaises(desktop.Problem):desktop.handle(self.db,"result",dict(id=task["id"]),"hermes")


    def test_same_intent_reloads_original_and_never_creates_again(self):
        self.pair()
        rid=str(uuid.uuid4())
        task=self.action("send",prompt="first",requestId=rid)
        with self.db:self.db.execute("UPDATE jobs SET state='done'")
        with patch.object(desktop,"pc") as post:
            self.assertEqual(self.action("send",prompt="first",requestId=rid),task)
            with self.assertRaises(desktop.Problem):self.action("send",prompt="changed",requestId=rid)
            post.assert_not_called()

    def test_hidden_team_work_counts_for_disconnect(self):
        self.start()
        with self.db:self.db.execute("UPDATE jobs SET origin='team'")
        status=self.action("status")
        self.assertTrue(status["device"]["busy"])
        self.assertFalse(status["tasks"])
        with self.assertRaises(desktop.Problem):self.action("stop",id=self.jid)

    def test_over_limit_never_closes_as_success(self):
        self.start()
        reply=self.poll(result=dict(self.result,oversize=True,state="failed",text="saved locally"))
        self.assertEqual(reply,{"held":self.jid})
        self.assertEqual(self.action("status")["tasks"][0]["reason"],"oversize")
        self.assertFalse(self.changes)

    def test_old_terminal_can_still_be_bound_to_the_original_answer(self):
        self.start()
        with self.db:self.db.execute("UPDATE jobs SET state='syncing',answer='answer',created=1")
        desktop.init(self.db)
        self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))
        self.assertEqual(len(self.comments),1)

    def test_reconcile_comment_21_after_lost_response(self):
        self.start()
        self.problem="after"
        self.poll(result=self.result)
        self.due()
        def pages(c,path,data=None,run=None):
            if "limit=20" in path and path.endswith("=20"):return [{}]*20
            if path.endswith("=200"):return [{}]*20+self.comments
            return self.board(c,path,data,run)
        with patch.object(desktop,"pc",side_effect=pages):
            self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))
        self.assertEqual(len(self.changes),1)

    def test_stopping_does_not_dispatch_a_pending_followup(self):
        self.start()
        self.poll(accepted=self.jid,live=dict(job=self.jid,root=self.info["roots"][0],thread="thread",turn="turn"))
        self.action("followup",id=self.jid,prompt="later",mode="queue")
        self.action("stop",id=self.jid)
        self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))
        self.poll()
        self.assertEqual(self.db.execute("SELECT state FROM followups").fetchone()[0],"missed")
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0],1)

    def test_poll_withdrawal_during_remote_recheck(self):
        self.queue()
        def race(c,path,data=None,run=None):
            if not data and not self.db.execute("SELECT 1 FROM job_receipts").fetchone():
                self.assertFalse(self.db.in_transaction)
                self.action("stop",id=self.jid)
            return self.board(c,path,data,run)
        with patch.object(desktop,"pc",side_effect=race):
            self.assertEqual(self.poll(accepted=self.jid),dict(ack=self.jid))
        self.assertEqual(self.action("status")["tasks"][0]["state"],"stopped")

    def test_fast_success_requires_receipt_identity(self):
        self.start()
        with self.assertRaises(desktop.Problem):
            self.poll(result=dict(self.result,turn="",receiptVersion=2))
        self.assertEqual(self.poll(result=dict(self.result,receiptVersion=2)),dict(ack=self.jid))

    def test_stale_catalog_needs_fresh_models_and_threads(self):
        self.pair()
        self.poll(models=["a"],threads=[])
        self.action("default-model",model="a")
        self.poll(catalogStale=True)
        self.assertTrue(self.action("status")["device"]["catalogStale"])
        with self.assertRaises(desktop.Problem):self.action("send",prompt="task")
        self.poll(models=["a"],threads=[])
        self.assertFalse(self.action("status")["device"]["catalogStale"])


    def test_direct_wake_after_seven_seconds_stays_direct(self):
        self.info.update(roots=["*"],team=True)
        self.pair()
        posted=[]
        def create(c,path,data=None,run=None):
            posted.append(data)
            self.issue.update(data,status="in_progress")
            return self.issue.copy()
        with patch.object(desktop,"pc",side_effect=create):
            task=self.action("send",prompt="original",root=r"D:\Work")
        jid=task["id"]
        self.assertEqual(posted[0]["assigneeAdapterOverrides"]["adapterConfig"]["payloadTemplate"]["cognivaDirect"],jid)
        with self.db:self.db.execute("UPDATE jobs SET issue=NULL,number=NULL WHERE id=?",(jid,))
        beat=dict(companyId="lab",agentId="worker",nativeIssueId=self.issue["id"])
        def native(c,path,data=None,run=None):
            if path.startswith("heartbeat-runs/"):return beat
            return self.board(c,path,data,run)
        waits=[]
        def tick(interval):
            self.assertFalse(self.db.in_transaction)
            if interval==.25:
                waits.append(interval)
                if len(waits)==28:
                    with self.db:self.db.execute("UPDATE jobs SET issue=?,number=? WHERE id=?",(self.issue["id"],task["number"],jid))
                return
            job=self.poll()["job"]
            self.assertFalse(job["delegated"])
            self.assertEqual((job["root"],job["id"]),(r"D:\Work",jid))
            self.assertEqual(self.poll(accepted=jid),dict(busy=jid))
            self.assertEqual(self.poll(result=dict(id=jid,thread="thread",turn="turn",state="done",text="reply")),dict(ack=jid))
        with patch.object(desktop,"pc",side_effect=native),patch.object(desktop.time,"sleep",side_effect=tick):
            desktop.wake(self.db,self.run_id)
        self.assertEqual(len(waits),28)
        self.assertEqual(self.action("status")["tasks"][0]["state"],"done")

    def test_membership_fetch_does_not_block_device_or_use_replaced_pair(self):
        self.info.update(roots=["*"],team=True)
        self.pair()
        beat=dict(companyId="lab",agentId="worker",nativeIssueId=self.issue["id"])
        self.issue.update(createdByAgentId="peer",title="request",description="request")
        def members(db):
            self.assertFalse(db.in_transaction)
            self.action("forget",code=desktop.device(db)["code"])
            self.pair()
            return [dict(id="peer")]
        with patch.object(desktop,"pc",side_effect=[beat,self.issue,{}]) as native, \
             patch.object(team,"members",side_effect=members):
            desktop.wake(self.db,self.run_id)
            self.assertEqual(native.call_args.args[2]["status"],"blocked")
        self.assertFalse(self.db.execute("SELECT 1 FROM jobs").fetchone())

    def test_hermes_lost_post_reconciles_without_start(self):
        self.info.update(roots=["*"],team=True)
        self.pair()
        def actor(key):return dict(company="lab",agent="hermes" if key=="paperclip-hermes" else "worker")
        def lost(c,path,data=None,run=None):
            if path.startswith("companies/"):
                self.issue.update(data,status="in_progress",createdByAgentId="hermes")
                raise TimeoutError()
            if path.startswith("heartbeat-runs/"):return dict(companyId="lab",agentId="worker",nativeIssueId=self.issue["id"])
            return self.board(c,path,data,run)
        with patch.object(desktop,"vault",side_effect=actor),patch.object(desktop,"pc",side_effect=lost), \
             patch.object(team,"members",side_effect=AssertionError("must not be a team task")):
            with self.db,self.assertRaises(desktop.Problem):
                desktop.handle(self.db,"send",dict(root=r"D:\Work",prompt="personal"),"hermes")
            desktop.wake(self.db,self.run_id)
            row=self.action("status")["tasks"][0]
            self.assertEqual(row["number"],self.issue["identifier"])
            self.assertTrue(self.action("reconcile",id=row["id"])["confirmed"])
            self.assertFalse(self.action("status")["tasks"][0]["unconfirmed"])
            self.assertNotIn("job",self.poll())
        self.assertEqual([c["status"] for c in self.changes],["blocked"])

    def test_same_job_mismatched_replay_not_acknowledged(self):
        self.start()
        self.result["receiptVersion"]=2
        self.problem="after"
        self.poll(result=self.result)
        self.due()
        self.assertEqual(self.poll(result=dict(self.result,text="foreign")),dict(held=self.jid))
        self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))

    def test_cancel_queue_without_stopping_turn(self):
        self.start()
        self.poll(accepted=self.jid,live=dict(job=self.jid,root=self.info["roots"][0],thread="thread",turn="turn"))
        self.action("followup",id=self.jid,mode="queue",prompt="cancel")
        item=self.action("status")["tasks"][0]["followups"][0]
        self.action("cancel-followup",id=item["id"])
        self.assertEqual(self.poll(accepted=self.jid),dict(busy=self.jid))
        self.assertEqual(self.poll(result=self.result),dict(ack=self.jid))
        self.assertNotIn("job",self.poll())

    def test_withdrawal_during_assignment_cancels_at_wake(self):
        self.pair()
        def create(c,path,data=None,run=None):
            self.issue.update(data,status="in_progress")
            self.action("stop",id=self.action("status")["tasks"][0]["id"])
            return self.issue.copy()
        with patch.object(desktop,"pc",side_effect=create):
            jid=self.action("send",prompt="cancel")["id"]
        def native(c,path,data=None,run=None):
            if path.startswith("heartbeat-runs/"):return dict(companyId="lab",agentId="worker",nativeIssueId=self.issue["id"])
            return self.board(c,path,data,run)
        with patch.object(desktop,"pc",side_effect=native),patch.object(desktop.time,"sleep",return_value=None):
            desktop.wake(self.db,self.run_id)
        self.assertEqual(self.issue["status"],"cancelled")
        self.assertEqual(self.poll(accepted=jid),dict(ack=jid))
        self.assertNotIn("job",self.poll())

    def test_receipt_check_never_creates_or_replays(self):
        self.pair()
        rid=str(uuid.uuid4())
        with patch.object(desktop,"pc",side_effect=AssertionError("check must stay local")) as post:
            for changes in [{},{"requestId":rid},{"requestId":"bad"},{"requestId":rid,"checkOnly":"true"}]:
                with self.subTest(changes=changes),self.assertRaises(desktop.Problem):
                    self.action("send",**({"prompt":"hello","checkOnly":"1"}|changes))
            post.assert_not_called()
            self.assertFalse(self.db.execute("SELECT 1 FROM jobs").fetchone())

    def test_receipt_check_query_only_and_same_intent(self):
        self.pair()
        rid=str(uuid.uuid4())
        fields=dict(requestId=rid,prompt="hello",code=desktop.device(self.db)["code"])
        task=self.action("send",**fields)
        with self.db:self.db.execute("UPDATE desktop SET seen=0")
        self.db.execute("PRAGMA query_only=1")
        with patch.object(desktop,"pc",side_effect=AssertionError("check must stay local")) as post:
            self.assertEqual(self.action("send",checkOnly="1",**fields),task)
            for changes in [dict(prompt="other"),dict(code="old"),dict(model="different")]:
                with self.assertRaises(desktop.Problem):self.action("send",checkOnly="1",**(fields|changes))
            post.assert_not_called()
        self.assertEqual(self.action("status")["tasks"][0]["requestId"],rid)
        self.assertNotIn("requestId",desktop.snapshot(self.db,False)["tasks"][0])

    def test_unconfirmed_check_keeps_original_job_and_blocks_model_request_number(self):
        self.pair()
        rid=str(uuid.uuid4())
        with patch.object(desktop,"pc",side_effect=TimeoutError()) as post:
            with self.assertRaises(desktop.Problem):self.action("send",prompt="hello",requestId=rid)
            with self.assertRaisesRegex(desktop.Problem,"api.paperclip_task"):
                self.action("send",prompt="hello",requestId=rid,checkOnly="1")
            with self.db,self.assertRaises(desktop.Problem):
                desktop.handle(self.db,"send",dict(prompt="hello",requestId=str(uuid.uuid4())),"hermes")
            self.assertEqual(post.call_count,1)
        self.assertEqual(self.action("status")["tasks"][0]["requestId"],rid)
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0],1)
