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
        self.issue=dict(id=str(uuid.uuid4()),identifier="COG-1",companyId="lab",assigneeAgentId="worker",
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
