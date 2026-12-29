"""No network. Real workspace handlers, in-memory SQLite, fake native transport and models."""
import json
import sqlite3
import time
import unittest
from unittest.mock import Mock, patch
from test_learning import Store, knowledge, studio, team, viking
import autolearn, desktop, delivery, plans, portal


class Automatic(unittest.TestCase):
    def test_ticket_numbers_and_key_boundaries(self):
        for label in ("TASK-", "CVASK-", "desk-"):
            self.assertFalse(autolearn.excluded("报价 "+label+"1234567890abcdef 复核"))
        for prefix in ("", "中文", "key=", "TASK-123456 "):
            self.assertTrue(autolearn.excluded(prefix+"sk-"+"A"*20))

    def setUp(self):
        # Business-rule tests call the same submit implementation inline.
        p=patch.object(autolearn,"defer",side_effect=autolearn.submit)
        p.start()
        self.addCleanup(p.stop)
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

    def test_literal_search_persists_filters_without_embedding_and_reverts(self):
        self.assertEqual(self.call("settings")["documentSearch"],"combined")
        self.switch()
        before=studio.config(self.db)
        self.call("document-search",mode="literal")
        self.db.commit()
        self.assertEqual(self.call("settings")["documentSearch"],"literal")
        self.assertEqual(studio.config(self.db),dict(before,documentSearch="literal"))
        root=viking.LIBRARY
        files=[root+f"/{i:02d}.md" for i in range(15)]
        observed=[]
        def native(path,body=None,**kw):
            observed.append(path)
            tags=["origin=cogniva","kind=report","by=owner"]
            if path=="search/grep":
                self.assertEqual(body["pattern"],r"price\.73")
                self.assertEqual(body["tags"],tags)
                return dict(files=[*files,files[1],root+"/.hidden.md",viking.INBOX+"/outside.md"])
            if path=="fs/attrs":
                self.assertIn(kw["uri"],files)
                return dict(attrs=dict(tags=tags if kw["uri"]!=files[-1] else []))
            self.assertEqual(path,"search/find")
            return dict(resources=[dict(uri=u,tags=tags,level=2) for u in files])
        args=dict(shelf="library",query="price.73",kind="report",author="owner",size="10")
        with patch.object(knowledge,"Client",return_value=native):
            first=self.call("list",**args)
            last=self.call("list",page="2",**args)
            self.assertTrue(first["more"])
            self.assertFalse(last["more"])
            self.assertEqual([r["uri"] for r in first["items"]+last["items"]],files[:-1])
            self.assertNotIn("search/find",observed)
            with self.assertRaises(studio.Issue):self.call("document-search",mode="bad")
            self.call("document-search",mode="combined")
            self.call("list",**args)
            self.assertIn("search/find",observed)

    def test_receipt_uses_scoped_native_diff_not_independent_newest_memory(self):
        self.switch()
        self.say("工作台纠正")
        db=self.db
        sid,task=db.execute("SELECT session,task FROM learning_receipts").fetchone()
        root="viking://user/workbench"
        archive=root+"/sessions/"+sid+"/history/archive_001"
        target=root+"/memories/experiences/quote.md"
        changes=dict(adds=[dict(uri=target,memory_type="experiences",after="must not be exported"),
                           dict(uri=target.replace("workbench","personal"),memory_type="experiences"),
                           dict(uri=target.replace("quote","../escape"),memory_type="experiences")],
                     updates=[dict(uri=target.replace("quote","net"),memory_type="experiences")])
        client=Mock()
        client.ls.return_value=dict(result=[])
        def native(path,**kw):
            if path=="tasks/"+task:return dict(status="completed",result=dict(memory_diff_uri=archive+"/memory_diff.json"))
            self.assertEqual(path,"content/read")
            return json.dumps(dict(archive_uri=archive,operations=changes))
        client.side_effect=native
        with patch.object(knowledge,"Client",return_value=client):
            row=self.call("recent-learning")["items"][0]
            self.assertEqual([m["change"] for m in row["changes"]],["adds","updates"])
            self.assertEqual(row["changes"][0]["uri"],target)
            self.assertNotIn("must not be exported",str(row))
            archive=archive.replace(sid,"other")
            client.reset_mock()
            row=self.call("recent-learning")["items"][0]
            self.assertIsNone(row["changes"])
            self.assertEqual(client.call_count,1)
            self.assertEqual(row["state"],"completed")

    def test_team_correction_is_read_for_a_new_reference_and_retained_on_pause(self):
        self.switch()
        submit=dict(reference="case-1",task="纠正，改用净重",result="报价先扣包装")
        team.execute(self.db,"dot","task_outcome",submit)
        matched=team.execute(self.db,"dot","learning_find",dict(query="报价"))["items"]
        uri=matched[0]["uri"]
        args=dict(reference="case-2",task="给下一批纸箱报价")
        with self.assertRaises(studio.Issue):
            team.execute(self.db,"grok","experience_apply",dict(args,uri=uri))
        applied=team.execute(self.db,"dot","experience_apply",dict(args,uri=uri))
        self.assertEqual(applied["content"],"报价按净重")
        outcome=team.execute(self.db,"dot","task_outcome",dict(args,result=applied["content"]))
        self.assertEqual(outcome["session"],applied["session"])
        self.assertEqual(self.store.commits,2)
        self.switch(False)
        team.execute(self.db,"dot","task_outcome",dict(submit,reference="case-3"))
        self.assertEqual(self.store.commits,2)
        self.assertEqual(self.call("learned-experience",role="dot",uri=uri)["messages"][0]["text"],"报价按净重")
        self.switch()
        self.assertEqual(self.store.commits,2)
        self.assertEqual(len(self.call("recent-learning")["items"]),2)

    def test_saved_route_cannot_claim_active_after_grant_expiry(self):
        self.switch()
        cfg=studio.config(self.db)
        self.assertFalse(knowledge.learning_state(self.db,cfg,True)["extractionPaused"])
        cfg["model"]=dict(id="other",url="https://other.invalid",ref="fixture2")
        studio.save(self.db,cfg)
        self.assertTrue(self.call("settings")["paused"])
        flags=knowledge.learning_state(self.db,cfg,True)
        self.assertTrue(flags["automatic"] and flags["experienceRecall"] and flags["extractionPaused"])
        self.assertFalse(knowledge.learning_state(self.db,cfg,False)["experienceRecall"])
        self.say("No active extraction route")
        self.assertEqual(self.store.commits,0)
        self.switch(False)
        self.assertFalse(knowledge.learning_state(self.db,studio.config(self.db),True)["automatic"])

    def test_vector_only_binding_excluded_from_submission_and_settings(self):
        route=dict(id="vectors",url="https://fixture.invalid",cabinet="lab")
        cfg=dict(knowledge=route,autoLearning="active")
        studio.save(self.db,cfg)
        self.db.execute("CREATE TABLE embedding_routes(binding TEXT)")
        self.db.execute("INSERT INTO embedding_routes VALUES(?)",(json.dumps(route),))
        with patch("cabinet.model_binding",return_value=(route,None)), \
             patch("cabinet.available_models",return_value={"kv-lab":route}):
            self.assertTrue(self.call("settings")["paused"])
            self.assertTrue(knowledge.learning_state(self.db,cfg,True)["extractionPaused"])
            autolearn.submit(self.db,autolearn.ticket(cfg),"owner","document","Doc","Doc","Example")
        self.assertFalse(self.store.sessions)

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
