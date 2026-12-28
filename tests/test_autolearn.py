"""No network. Real workspace handlers, in-memory SQLite, fake native transport and models."""
import sqlite3
import time
import unittest
from unittest.mock import patch
from test_learning import Store, knowledge, studio, team, viking
import autolearn, desktop, delivery, plans, portal


class Automatic(unittest.TestCase):
    def test_ticket_numbers_and_key_boundaries(self):
        for label in ("TASK-", "CVASK-", "desk-"):
            self.assertFalse(autolearn.excluded("报价 "+label+"1234567890abcdef 复核"))
        for prefix in ("", "中文", "key=", "TASK-123456 "):
            self.assertTrue(autolearn.excluded(prefix+"sk-"+"A"*20))

    def setUp(self):
        self.db=db=sqlite3.connect(":memory:")
        db.row_factory=sqlite3.Row
        self.addCleanup(db.close)
        studio.dbinit(db)
        desktop.init(db)
        self.store=Store()
        self.requests=[]
        self.model=dict(id="fiction",ref="fixture",url="https://fiction.invalid")
        studio.save(db,dict(model=self.model,knowledge=self.model))
        db.commit()
        self.enterContext(patch.object(knowledge,"read",return_value=True))
        self.enterContext(patch.object(knowledge,"Client",side_effect=self.native))
        self.enterContext(patch.object(studio,"gateway",side_effect=self.gateway))

    def native(self,role="owner"):
        transport=self.store.client(role)
        store=self.store
        class Fake:
            def read(self,uri):return transport.read(uri)
            def __call__(self,path,body=None,**kw):
                if path.startswith("tasks/"):return dict(status="completed")
                if path=="content/read":return transport.read(kw["uri"])
                if path=="content/batch-write":
                    op,=body["operations"]
                    return dict(root_uri=viking.LIBRARY,created=[op["uri"]],updated=[],unchanged=[],vector_status="complete")
                result=transport(path,body,**kw)
                if path.endswith("/commit"):
                    sid=path.split("/")[1]
                    first=store.sessions[role,sid]["messages"][0]["parts"][0]["text"]
                    if "改用净重" in first:
                        store.docs["viking://user/"+role+"/memories/experiences/按净重报价.md"]="报价按净重"
                return result
            def ls(self,root,**kw):
                return dict(result=[dict(uri=u) for u in store.docs])
        return Fake()

    def gateway(self,path,payload,*args):
        messages=payload["messages"]
        self.requests.append(messages)
        answer="净重" if "报价按净重" in str(messages) else "毛重"
        return dict(choices=[dict(message=dict(content=answer))]),{}

    def say(self,value,who="workbench"):
        cid=studio.chats(self.db,"new",dict(persona=who))["id"]
        self.db.commit()
        result=studio.chats(self.db,"say",dict(id=cid,value=value,page="private ui metadata"))
        self.db.commit()
        return result["answer"]

    def call(self,action,**data):
        return knowledge.handle(self.db,action,data)

    def switch(self,on=True):
        self.assertEqual(self.call("automatic",enable="1" if on else "0"),dict(automatic=on))
        self.db.commit()

    def test_correction_and_next_new_session(self):
        self.assertFalse(self.call("settings")["automatic"])
        self.say("改用净重")
        self.assertEqual(self.store.commits,0)
        self.switch()
        self.assertEqual(self.say("报价方法？"),"毛重")
        self.say("纠正，请改用净重")
        self.assertEqual(self.say("下一批如何报价？"),"净重")
        self.assertNotIn("private ui metadata",str(self.store.sessions))
        self.assertEqual(self.say("下一批如何报价？","personal"),"毛重")
        info=self.call("recent-learning")
        self.assertEqual([m["title"] for m in info["memories"]],["按净重报价"])
        self.assertEqual(info["items"][2]["state"],"completed")
        self.assertIn("改用净重",info["items"][2]["source"])
        self.assertNotIn("fixture",str(info))
        row=info["memories"][0]
        self.assertEqual(self.call("learned-experience",**row)["messages"][0]["text"],"报价按净重")
        with self.assertRaises(studio.Issue):self.call("learned-experience",role="personal",uri=row["uri"])
        with self.assertRaises(studio.Issue):self.call("learning-source",session="cv-auto-"+"1"*32)

    def test_no_backfill_even_if_paused_during_batch(self):
        self.switch()
        self.say("改用净重")
        self.store.after_batch=lambda:(self.switch(False),self.switch())
        self.say("interrupted")
        self.store.after_batch=None
        self.switch(False)
        self.say("paused")
        self.switch()
        self.assertEqual(self.say("如何报价？"),"净重")
        self.assertEqual(self.store.commits,2)
        self.assertNotIn("paused",str(self.store.sessions))
        self.assertEqual(len(self.call("recent-learning")["items"]),2)

    def test_secrets_and_one_time_only(self):
        self.switch()
        for text in ("仅这次使用","仅本次使用","不要学习","this time only","don't remember this",
                     "密码是 demo","api_key: fixture","token=abc","-----BEGIN RSA PRIVATE KEY-----"):
            self.say(text)
        with patch.object(studio,"gateway",return_value=({"choices":[{"message":{"content":"密码为演示值"}}]},{})):
            self.say("temporary")
        self.assertFalse(self.store.sessions)
        self.assertEqual(self.call("recent-learning")["items"],[])

    def test_documents_owner_only_and_no_historical_scan(self):
        self.switch()
        with patch.object(knowledge,"detail",return_value={}):
            self.call("save",kind="report",title="Report",text="New material")
            self.call("save",kind="report",title="Private",text="仅这次使用")
        self.assertEqual(self.store.commits,1)
        self.assertEqual(next(iter(self.store.sessions))[0],"owner")
        self.assertEqual(self.call("recent-learning")["items"][0]["source"],"Report")
        self.assertFalse(self.store.acl_writes)

    def test_existing_schedule_new_occurrence_only(self):
        plans.schema(self.db)
        delivery.schema(self.db)
        self.db.executescript("CREATE TABLE owner(id INT,zone TEXT);INSERT INTO owner VALUES(1,'UTC');")
        def enqueue(key):
            with patch.object(portal,"identities",return_value=({"member":"dot"},None)):
                plans.enqueue(self.db,key,"Daily",dict(kind="agent",agent="member"),prompt="New work")
            self.db.execute("UPDATE occurrences SET issue=?,state='assigned' WHERE id=?",(key,key))
            self.db.commit()
        def finish(key):
            row=self.db.execute("SELECT * FROM occurrences WHERE id=?",(key,)).fetchone()
            issue=dict(status="done",agent="member",messages=[dict(agent="member",body="Work result")])
            with patch.object(portal,"details",return_value=issue):
                plans.collect(self.db,row,{})
        self.switch()
        enqueue("old")
        self.switch(False)
        enqueue("paused")
        self.switch()
        enqueue("current")
        for key in ("old","paused","current"):finish(key)
        self.assertEqual(self.store.commits,1)
        self.assertEqual(self.call("recent-learning")["items"][0]["source"],"Daily · current")

    def test_device_result_once_after_confirmation(self):
        self.switch()
        db=self.db
        db.execute("INSERT INTO desktop(slot,fingerprint) VALUES(1,'fixture')")
        db.execute("""INSERT INTO jobs(id,device,kind,prompt,state,answer,origin,created)
                   VALUES('a','fixture','send','Quote','syncing','Result','web',?)""",(time.time(),))
        db.execute("INSERT INTO job_receipts(job,terminal) VALUES('a','done')")
        db.commit()
        with patch.object(desktop,"sync_issue",return_value=True):
            desktop.settle(db,"a")
            desktop.settle(db,"a")
        self.assertEqual(self.store.commits,1)

    def test_new_shared_result_only_once(self):
        self.switch()
        args=dict(kind="report",title="Sample",text="Check printed code")
        for _ in range(2):team.execute(self.db,"dot","knowledge_share",args)
        self.assertEqual(self.store.commits,1)
        self.assertEqual(next(iter(self.store.sessions))[0],"dot")

    def test_team_single_submission_and_pause(self):
        self.switch()
        data=dict(task="Check",result="Confirmed",reference="job1")
        for _ in range(2):team.execute(self.db,"dot","task_outcome",data)
        self.assertEqual(self.store.commits,1)
        self.assertEqual(self.call("recent-learning")["items"][0]["role"],"dot")
        self.switch(False)
        team.execute(self.db,"dot","task_outcome",dict(data,reference="job2"))
        self.assertEqual(self.store.commits,1)

    def test_source_text_only_and_fixed_identity(self):
        self.switch()
        self.say("Check weights")
        sid=self.call("recent-learning")["items"][0]["session"]
        with patch.object(knowledge,"Client") as client:
            client().raw.return_value={"result":[]}
            client().return_value='{"role":"user","parts":[{"type":"text","text":"visible"},{"type":"tool","text":"private"}]}'
            page=self.call("learning-source",session=sid,role="owner")
            self.assertEqual(page["role"],"workbench")
            self.assertEqual(page["messages"][0]["text"],"visible")
            self.assertNotIn("private",str(page))

    def test_lost_receipt_does_not_resubmit(self):
        self.switch()
        with patch.object(knowledge,"task_record",side_effect=TimeoutError) as call:
            self.assertEqual(self.say("Check weights"),"毛重")
            self.assertEqual(self.call("recent-learning")["items"][0]["state"],"unconfirmed")
            self.assertEqual(call.call_count,1)

    def test_missing_route_and_legacy(self):
        studio.save(self.db,dict(model=self.model))
        with self.assertRaises(studio.Issue):self.switch()
        studio.save(self.db,dict(model=self.model,knowledge=self.model,recall=["personal"]))
        self.assertTrue(self.call("settings")["legacy"])
        self.switch()
        self.assertFalse(self.call("settings")["recall"])
        self.assertEqual(self.call("settings")["extraction"]["provider"],"fiction.invalid")
        self.call("configure",model=self.call("settings")["model"])
        self.assertEqual(self.call("settings")["learning"],list(viking.AGENTS))
        self.switch(False)
        self.assertFalse(self.call("settings")["learning"])
