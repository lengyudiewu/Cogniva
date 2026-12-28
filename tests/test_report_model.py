"""Offline integration using the real planner, SQLite queue, wake and poll endpoints."""
import hashlib,json,sqlite3,sys,time,unittest,uuid
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import app,desktop,delivery,locker,plans,portal,studio,team,viking

class ReportModel(unittest.TestCase):
    def setUp(self):
        self.db=db=sqlite3.connect(":memory:")
        db.row_factory=sqlite3.Row
        self.addCleanup(db.close)
        desktop.init(db)
        plans.schema(db)
        delivery.schema(db)
        db.executescript("""CREATE TABLE owner(id INT,zone TEXT);
            INSERT INTO owner VALUES(1,'UTC');
            CREATE TABLE external_members(agent TEXT,name TEXT,kind TEXT);""")
        self.secret="x"*64
        db.execute("""INSERT INTO desktop(slot,fingerprint,roots,seen,machine,catalog,team,mode,code)
                   VALUES(1,?,'["*"]',?,'Fixture','[]','yes','true','mockcode')""",(hashlib.sha256(self.secret.encode()).hexdigest(),time.time()))
        db.commit()
        self.adapter="http"
        self.issues={}
        self.runs={}
        def fake(owner,name,**kw):
            m=patch.object(owner,name,**kw)
            self.addCleanup(m.stop)
            return m.start()
        for owner in [desktop,locker,team,portal]:
            fake(owner,"vault",side_effect=lambda key:dict(agent=key.split("-")[-1],company="lab"))
        fake(desktop,"pc",side_effect=self.pc)
        fake(desktop,"team_key",return_value="fixture")
        fake(portal,"read",return_value=dict(hermes="hermes"))
        fake(studio,"config",return_value=dict(active=True,model={"id":"default"}))
        fake(studio,"report",return_value=dict(online=True))
        fake(delivery,"address",return_value="fake:owner")
        fake(portal,"work",side_effect=lambda *a,**k:list(self.issues.values()))
        fake(portal,"details",side_effect=lambda c,d:self.issues[d["id"]])
        self.write=fake(viking,"Client").return_value
        def batch(route,data,**kw):
            self.assertEqual(route,"content/batch-write")
            op,=data["operations"]
            self.assertTrue(op["if_absent"])
            return dict(root_uri=viking.LIBRARY,created=[op["uri"]],updated=[],unchanged=[],vector_status="complete")
        self.write.side_effect=batch
        self.poll(models=[dict(name="lab-A"),dict(name="lab-B")])
        self.input=dict(notify=plans.notification(self.db),kind="agent",agent="codex",name="Fixture",prompt="Compare apples",partners="hermes",
                        edition="1",repeat="daily",time="06:00",lang="en",models='{"codex":"lab-B"}')

    def poll(self,**kwargs):
        kwargs.setdefault("models",None)
        with self.db:
            return desktop.poll(self.db,dict(team=True,readOnly=True,roots=["*"],**kwargs),self.secret)

    def pc(self,c,path,data=None,run=None):
        key=path.split("/")[-1]
        if key=="agents":
            return [dict(id=k,status="idle",lifecycleState="ready",adapterType=a)
                    for k,a in [("hermes","hermes_gateway"),("codex",self.adapter)]]
        if key=="issues":
            uid=str(uuid.uuid4())
            item=dict(**data,id=uid,companyId="lab",createdByAgentId=c["agent"],identifier="F-1",
                      agent=data.get("assigneeAgentId"),messages=[],at=portal.utc(time.time()))
            self.assertEqual(item["status"],"todo")
            self.issues[uid]=item
            if hasattr(self,"early"):self.early(item)
            return item
        if path.startswith("heartbeat-runs/"):return self.runs[key]
        item=self.issues[key]
        if data:
            self.assertEqual(run,item["checkoutRunId"])
            item.update(status=data["status"],messages=[dict(agent=c["agent"],body=data["comment"],at=portal.utc(time.time()))],
                        comment=dict(authorAgentId=c["agent"],body=data["comment"],issueId=key,
                                     createdByRunId=run,companyId=c["company"]))
        return item

    def send(self,**updates):
        route,_=plans.spec(self.db,self.input|updates)
        plans.enqueue(self.db,str(uuid.uuid4()),"Fixture",route,prompt=self.input["prompt"])
        plans.process(self.db)
        return list(self.issues.values())[-1]

    def wake(self,item,actual="lab-B",drop=False,bind=None,sequence=None):
        run=str(uuid.uuid4())
        self.runs[run]=dict(companyId="lab",agentId="codex",nativeIssueId=item["id"])
        item.update(status="in_progress",checkoutRunId=run)
        jobs=[]
        def tick(_):
            if _==.25 and bind:
                bind()
                return
            if sequence:
                jobs.append(sequence())
                return
            if jobs:raise AssertionError("unexpected wait")
            if drop:
                self.assertIn("ack",self.poll(models=[]))
                jobs.append(None)
                return
            j=self.poll()["job"]
            jobs.append(j)
            self.assertTrue(j["delegated"])
            self.assertEqual(self.poll(accepted=j["id"])["busy"],j["id"])
            self.poll(result=dict(id=j["id"],state="done",actualModel=actual,text="Brief\n---\nEvidence"))
        with patch.object(desktop.time,"sleep",side_effect=tick):
            desktop.wake(self.db,run)
        return jobs[0] if jobs else None

    def test_targets_and_validation(self):
        def choices():
            return {m["id"]:m.get("models") for m in plans.handle(self.db,"targets",{})["members"]}
        self.assertEqual(choices(),{"codex":["lab-A","lab-B"],"hermes":None})
        for change in [dict(models=v) for v in ('{}','[]','null','{"codex":"lab-Z"}','{"hermes":"lab-A"}',
                       '{"codex":false}','{"codex":["lab-A"]}','{"codex":"lab-A","codex":"lab-B"}')]+[
                       dict(agent="hermes",partners=""),dict(edition="0"),dict(kind="backup",scopes="history")]:
            with self.subTest(change=change),self.assertRaises(studio.Issue):
                plans.spec(self.db,self.input|change)
        self.adapter="codex_local"
        self.assertIsNone(choices()["codex"])
        self.adapter="http"
        self.poll(models=["legacy"])
        self.assertIsNone(choices()["codex"])
        self.poll(models=[])
        self.assertIsNone(choices()["codex"])

    def test_save_edit_and_fire(self):
        ref=uuid.uuid4().hex
        job=dict(id="test",ref=ref,name=self.input["name"],prompt=self.input["prompt"],schedule=dict(kind="cron",expr="0 6 * * *"))
        with patch.object(plans,"control",side_effect=lambda *a,**k:dict(job)):
            plans.handle(self.db,"update",dict(**self.input,op="create",request=ref))
            row=plans.data_for(self.db,dict(job))
            self.assertEqual(row["target"]["models"],{"codex":"lab-B"})
            with patch.object(plans,"control",return_value=dict(instant="2026-12-01T00:00:00Z",execution="e",**job)):
                self.assertFalse(plans.fire(self.db,ref)["duplicate"])
                self.assertTrue(plans.fire(self.db,ref)["duplicate"])
            plans.handle(self.db,"update",self.input|dict(op="edit",id="test",request=uuid.uuid4().hex,models='{"codex":"lab-A"}'))
        plans.process(self.db)
        issue=next(iter(self.issues.values()))
        self.assertEqual(self.wake(issue)["model"],"lab-B")
        plans.process(self.db)
        self.write.assert_called_once()
        self.assertEqual(self.db.execute("SELECT text FROM forwards").fetchone()[0],"Brief")

    def test_partner_then_author(self):
        item=self.send(agent="hermes",partners="codex")
        self.assertEqual(item["agent"],"codex")
        self.assertEqual(self.wake(item)["model"],"lab-B")
        plans.process(self.db)
        self.assertFalse(self.db.execute("SELECT 1 FROM forwards").fetchone())
        plans.process(self.db)
        author=list(self.issues.values())[-1]
        self.assertEqual(author["agent"],"hermes")
        self.assertIn("Evidence",author["description"])
        self.assertNotIn("Invite these members",author["description"])
        author.update(status="done",messages=[dict(agent="hermes",at=portal.utc(time.time()),body="Summary\n---\nFull")])
        plans.process(self.db)
        self.assertEqual(self.write.call_args.args[1]["operations"][0]["content"],"Full")
        self.assertEqual(self.db.execute("SELECT text FROM forwards").fetchone()[0],"Summary")

    def test_exclusion_respected_through_contribution_and_author(self):
        import autolearn
        studio.config.return_value.update(autoLearning="on",knowledge="authorized")
        self.input["prompt"]="仅这次使用"
        with patch.object(autolearn,"submit") as learn:
            contributor=self.send(agent="hermes",partners="codex")
            self.wake(contributor)
            plans.process(self.db)
            plans.process(self.db)
            author=list(self.issues.values())[-1]
            self.assertEqual(author["agent"],"hermes")
            author.update(status="done",messages=[dict(agent="hermes",at=portal.utc(time.time()),body="Summary\n---\nFull")])
            plans.process(self.db)
            self.write.assert_called_once()
            learn.assert_not_called()

    def test_exclusion_and_epoch_apply_to_selected_model(self):
        import autolearn
        studio.config.return_value.update(autoLearning="first",knowledge="authorized")
        with patch.object(autolearn,"submit") as learn:
            self.input["prompt"]="This time only"
            self.wake(self.send())
            plans.process(self.db)
            self.input["prompt"]="Normal request"
            self.wake(self.send())
            studio.config.return_value.update(autoLearning="reopened")
            plans.process(self.db)
            learn.assert_not_called()
            self.wake(self.send())
            plans.process(self.db)
            plans.process(self.db)
            learn.assert_called_once()

    def test_mismatch_and_next_ordinary(self):
        item=self.send()
        self.wake(item,actual="lab-A")
        plans.process(self.db)
        self.assertEqual(item["status"],"cancelled")
        self.write.assert_not_called()
        del self.input["models"]
        other=self.send(edition="0")
        self.assertNotIn("---",other["description"])
        self.assertEqual(self.wake(other)["model"],"")
        self.assertEqual(other["status"],"done")
        self.assertEqual(self.wake(self.send())["model"],"")

    def test_early_wake_and_title_change(self):
        # Simulate POST still in flight: delay committing the exact binding
        # until the wake starts waiting, with no open DB write transaction.
        item=self.send()
        item["title"]="renamed"
        uid=item["id"]
        row=self.db.execute("SELECT * FROM report_tasks WHERE issue=?",(uid,)).fetchone()
        self.db.execute("UPDATE report_tasks SET issue='pending' WHERE issue=?",(uid,))
        self.db.execute("UPDATE occurrences SET state='working',issue=NULL WHERE id=?",(row["occurrence"],))
        self.db.commit()
        def bind():
            self.db.execute("UPDATE report_tasks SET issue=? WHERE issue='pending'",(uid,))
            self.db.execute("UPDATE occurrences SET issue=?,state='assigned' WHERE id=?",(uid,row["occurrence"]))
            self.db.commit()
        self.assertEqual(self.wake(item,bind=bind)["model"],"lab-B")
        plans.process(self.db)
        self.write.assert_called_once()
        del self.input["models"]
        item=self.send(edition="0",name="[CV-model] Ordinary")
        item["title"]="[CV-model] Ordinary"
        self.assertEqual(self.wake(item)["model"],"")

    def test_creation_timeout_never_replays(self):
        def lost(item):raise TimeoutError()
        self.early=lost
        item=self.send()
        self.assertEqual(self.db.execute("SELECT state FROM occurrences").fetchone()[0],"unconfirmed")
        self.assertIsNone(self.wake(item))
        self.assertEqual(item["status"],"blocked")
        plans.process(self.db)
        self.assertEqual(len(self.issues),1)

    def test_restart_before_and_after_contribution(self):
        def restart():
            with patch.object(plans.threading.Thread,"start"),patch("parcels.recover",create=True):
                desktop.init(self.db)
                plans.launch(lambda:self.db)
        item=self.send(agent="hermes",partners="codex")
        restart()
        self.assertEqual(self.wake(item)["model"],"lab-B")
        plans.process(self.db)
        restart()
        plans.process(self.db)
        restart()
        plans.process(self.db)
        self.assertEqual(len(self.issues),2)
        receipt=plans.receipt_rows(self.db,dict(page="1",size="10"))["items"][0]
        self.assertEqual((receipt["modelIssue"],receipt["modelAgent"],receipt["selectedModel"]),
                         (item["id"],"codex","lab-B"))
        self.assertNotEqual(receipt["issue"],item["id"])

    def test_restart_interrupted_create(self):
        class Crash(BaseException):pass
        def early(item):raise Crash()
        self.early=early
        with self.assertRaises(Crash):self.send()
        with patch.object(plans.threading.Thread,"start"),patch("parcels.recover",create=True):
            plans.launch(lambda:self.db)
        plans.process(self.db)
        self.assertEqual(len(self.issues),1)
        self.assertEqual(self.db.execute("SELECT detail FROM occurrences").fetchone()[0],"api.plan_restart")
        self.assertIsNone(self.wake(next(iter(self.issues.values()))))

    def test_simultaneous_same_prompt_reverse_order(self):
        first=self.send()
        second=self.send(models='{"codex":"lab-A"}')
        self.assertEqual(first["description"],second["description"])
        self.assertTrue(first["allowDuplicate"] and second["allowDuplicate"])
        self.assertNotEqual(first["idempotencyKey"],second["idempotencyKey"])
        self.assertEqual(self.wake(second,actual="lab-A")["model"],"lab-A")
        self.assertEqual(self.wake(first)["model"],"lab-B")
        plans.process(self.db)
        self.assertEqual(self.write.call_count,2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM forwards").fetchone()[0],2)

    def heartbeat_case(self,partner,mode):
        item=self.send(**(dict(agent="hermes",partners="codex") if partner else {}))
        def sequence():
            first=self.poll(models=None)["job"]
            self.assertEqual(first["model"],"lab-B")
            if mode=="revoked":
                self.db.execute("UPDATE occurrences SET state='unconfirmed' WHERE issue=?",(item["id"],))
                self.db.commit()
            if mode in ("empty","removed","revoked"):
                update={"empty":[],"removed":[dict(name="lab-A")],"revoked":None}[mode]
                self.assertEqual(self.poll(models=update),dict(ack=first["id"]))
                return first
            again=self.poll(models=[dict(name="lab-A"),dict(name="lab-B")])["job"]
            self.assertEqual((again["id"],again["model"]),(first["id"],"lab-B"))
            self.assertEqual(self.poll(accepted=first["id"],models=None),dict(busy=first["id"]))
            self.assertEqual(self.poll(accepted=first["id"],models=None),dict(busy=first["id"]))
            self.poll(models=None,result=dict(id=first["id"],state="done",
                actualModel="lab-A" if mode=="mismatch" else "lab-B",text="Brief\n---\nFull"))
            return first
        self.wake(item,sequence=sequence)
        self.assertEqual(item["status"],"done" if mode=="repeat" else "cancelled")
        plans.process(self.db)
        if mode!="repeat":
            self.assertFalse(self.db.execute("SELECT 1 FROM forwards").fetchone())
            self.assertEqual(len(self.issues),1)
            self.write.assert_not_called()

    def test_author_idle_catalog(self):self.heartbeat_case(False,"repeat")
    def test_partner_idle_catalog(self):self.heartbeat_case(True,"repeat")
    def test_author_empty_catalog(self):self.heartbeat_case(False,"empty")
    def test_partner_empty_catalog(self):self.heartbeat_case(True,"empty")
    def test_author_removed_choice(self):self.heartbeat_case(False,"removed")
    def test_partner_removed_choice(self):self.heartbeat_case(True,"removed")
    def test_author_revoked(self):self.heartbeat_case(False,"revoked")
    def test_partner_revoked(self):self.heartbeat_case(True,"revoked")
    def test_author_actual_mismatch(self):self.heartbeat_case(False,"mismatch")
    def test_partner_actual_mismatch(self):self.heartbeat_case(True,"mismatch")

    def disconnected(self,partner):
        item=self.send(**(dict(agent="hermes",partners="codex") if partner else {}))
        with self.db:desktop.handle(self.db,"forget",{"code":"mockcode"})
        self.assertEqual(self.poll(models=None),{"unbound":True})
        self.assertIsNone(self.wake(item))
        self.assertEqual(item["status"],"blocked")
        self.assertFalse(self.db.execute("SELECT 1 FROM jobs").fetchone())
    def test_author_unpaired(self):self.disconnected(False)
    def test_partner_unpaired(self):self.disconnected(True)

    def test_duplicate_response_never_binds(self):
        self.early=lambda item:item.update(deduplicated=True)
        item=self.send()
        self.assertEqual(self.db.execute("SELECT state FROM occurrences").fetchone()[0],"failed")
        self.assertFalse(self.db.execute("SELECT 1 FROM report_tasks").fetchone())
        self.assertIsNone(self.wake(item))
        self.assertEqual(item["status"],"blocked")

    def test_removed_before_dispatch(self):
        route,_=plans.spec(self.db,self.input)
        plans.enqueue(self.db,"one","Fixture",route,prompt="Test")
        self.poll(models=[])
        plans.process(self.db)
        self.assertFalse(self.issues)
        self.assertEqual(self.db.execute("SELECT detail FROM occurrences").fetchone()[0],"api.models_changed")

    def test_removed_at_wake(self):
        item=self.send()
        self.poll(models=[])
        self.assertIsNone(self.wake(item))
        self.assertEqual(item["status"],"blocked")
        plans.process(self.db)
        self.assertFalse(self.db.execute("SELECT 1 FROM forwards").fetchone())
        self.assertEqual(self.db.execute("SELECT detail FROM occurrences").fetchone()[0],"api.report_model_failed")

    def test_removed_at_poll(self):
        item=self.send(agent="hermes",partners="codex")
        self.wake(item,drop=True)
        plans.process(self.db)
        self.assertEqual(item["status"],"cancelled")
        self.assertEqual(len(self.issues),1)
        self.assertFalse(self.db.execute("SELECT 1 FROM forwards").fetchone())
