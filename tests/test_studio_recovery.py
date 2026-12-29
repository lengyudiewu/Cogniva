"""Controlled interleavings with separate SQLite connections. No network."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio
import autolearn, delivery, engine


class Recovery(unittest.TestCase):
    def setUp(self):
        self.path=Path(self.enterContext(tempfile.TemporaryDirectory()))/"test.db"
        self.db=self.connect()
        self.db.executescript("CREATE TABLE owner(zone,step);INSERT INTO owner VALUES('UTC','home');")
        studio.dbinit(self.db)
        self.files={"status.json":dict(installed=True,rev="a")}
        self.values={}
        self.posts=[]
        self.enterContext(patch.dict(studio.wxlogin,{},clear=True))
        self.enterContext(patch.object(studio,"read",self.files.get))
        self.enterContext(patch.object(studio,"write",self.write))
        self.enterContext(patch.object(studio,"vault",self.vault))
        self.enterContext(patch.object(studio.time,"sleep",lambda _:None))
        self.http=self.enterContext(patch.object(studio,"http",side_effect=AssertionError))
        self.gateway=self.enterContext(patch.object(studio,"gateway",return_value={
            "status":"ok","platforms":{k:{"state":"connected"} for k in ("feishu","telegram")}}))
        studio.save(self.db,dict(active=True,model={"id":"old"},rev="a",profile={"name":"Test"},
            knowledgeMode="fixed",autoLearning="first",learning=["hermes"],
            channels={"feishu":"F","telegram":"T"},bindings={"feishu":"one","telegram":"two"},notify="feishu"))
        self.db.commit()

    def connect(self):
        db=sqlite3.connect(self.path,timeout=.1)
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        return db

    def write(self,key,value):
        self.files[key]=value
        if key=="out.json":
            self.posts.append(value)
            self.files["sent.json"]=dict(nonce=value["nonce"],ok=True)

    def vault(self,key,value=None,erase=False):
        if erase:self.values.pop(key,None)
        elif value is not None:self.values[key]=value
        else:return self.values[key]

    def call(self,op,**data):
        with self.db:return studio.handle(self.db,dict(step="home",zone="UTC"),op,data)

    def test_empty_model_reply_is_distinct_from_invalid_format(self):
        for result,code in (({"choices":[{"message":{"content":""}}]},"api.model_empty"),({},"api.invalid_response")):
            with patch.object(studio,"http",return_value=result), self.assertRaisesRegex(studio.Issue,code):
                studio.verify_compatible("https://model.invalid","test","example")

    def test_slow_model_preserves_newer_choices(self):
        def pause(*args):
            with self.connect() as other:
                autolearn.toggle(other,{"enable":"0"})
                studio.handle(other,dict(step="home"),"notify",dict(platform="",binding=""))
        with patch.object(studio,"verify_compatible",pause):
            self.call("model",provider="DeepSeek",model="new",key="fixture")
        cfg=studio.config(self.db)
        self.assertEqual(cfg["model"]["id"],"new")
        self.assertFalse(cfg["autoLearning"] or cfg["learning"] or cfg["notify"])

    def test_disable_during_model(self):
        def disable(*args):
            with self.connect() as other:studio.handle(other,dict(step="home"),"disable",{})
        with patch.object(studio,"verify_compatible",disable),self.assertRaises(studio.Issue):
            self.call("model",provider="DeepSeek",model="new",key="fixture")
        self.assertFalse(studio.config(self.db)["active"])
        self.assertFalse(self.files["job.json"]["active"])
        self.assertFalse(self.values)

    def test_late_qr_does_not_write(self):
        for cancel in (False,True):
            studio.wxlogin["old"]=["code",studio.wxroot,studio.now()]
            def late(*args,**kwargs):
                if cancel:self.call("qr-cancel",nonce="old")
                else:studio.wxlogin.clear()
                return dict(status="confirmed",ilink_bot_id="owner",ilink_user_id="peer",bot_token="sample")
            self.http.side_effect=late
            with self.assertRaises(studio.Issue):self.call("bind",platform="weixin",nonce="old")
            self.assertFalse(self.values)
            self.assertNotIn("weixin",studio.config(self.db)["channels"])

    def test_unversioned_page_cannot_change_current_binding(self):
        self.call("notify",platform="")
        before=studio.config(self.db)
        for action,extra in [("notify",{}),("home",{"enabled":"0"}),("unlink",{}),
                             ("bind",dict(app="app",user="ou_b",token="new"))]:
            for hint in ({},{"binding":""},{"binding":"stale"}):
                with self.subTest(action=action,hint=hint),self.assertRaisesRegex(studio.Issue,"api.connection_changed"):
                    self.call(action,platform="feishu",**extra,**hint)
        self.assertEqual(studio.config(self.db),before)
        self.http.assert_not_called()
        self.call("notify",platform="feishu",binding="one")
        self.call("home",platform="feishu",binding="one",enabled="0")
        self.assertFalse(studio.config(self.db)["homes"]["feishu"])
        self.call("unlink",platform="feishu",binding="one")
        self.assertFalse(studio.config(self.db)["notify"])

    def test_unversioned_legacy_channel_can_be_managed(self):
        cfg=studio.config(self.db)
        del cfg["bindings"]["telegram"]
        studio.save(self.db,cfg)
        self.call("notify",platform="telegram")
        self.assertEqual(delivery.address(self.db),"telegram")
        self.call("unlink",platform="telegram",binding="")
        self.assertFalse(delivery.address(self.db))

    def test_flush_keeps_notification_enqueued_for_new_target(self):
        self.call("notify",platform="telegram",binding="two")
        old_id=delivery.enqueue(self.db,"schedule-old",delivery.address(self.db),"old")
        self.db.commit()
        address=delivery.address
        switched=[]
        def change_after_read(db):
            before=address(db)
            if not switched:
                with self.connect() as other:
                    studio.handle(other,dict(step="home"),"notify",dict(platform="feishu",binding="one"))
                    switched.append(delivery.enqueue(other,"schedule-new",address(other),"new"))
            return before
        with patch.object(delivery,"address",change_after_read):
            delivery.flush(self.db)
        self.assertEqual(delivery.address(self.db),"feishu:one")
        def state(uid):
            return tuple(self.db.execute("SELECT state,text FROM forwards WHERE id=?",(uid,)).fetchone())
        self.assertEqual(state(switched[0]),("waiting","new"))
        for _ in range(2):delivery.flush(self.db)
        self.assertEqual(state(old_id),("detached",None))
        self.assertEqual(state(switched[0]),("sent",None))
        self.assertEqual([(p["channel"],p["body"]) for p in self.posts],[("feishu","new")])

    def test_route_read_is_locked_but_health_wait_is_not(self):
        keep=delivery.enqueue(self.db,"schedule-first",delivery.address(self.db),"first")
        self.db.commit()
        other=self.connect()
        other.execute("PRAGMA busy_timeout=0")
        observed=[]
        destination=studio.destination
        def read_route(cfg):
            if not observed:
                with self.assertRaisesRegex(sqlite3.OperationalError,"locked"):
                    other.execute("BEGIN IMMEDIATE")
                observed.append("locked")
            return destination(cfg)
        def probe(cfg):
            with other:
                studio.handle(other,dict(step="home"),"notify",dict(platform="telegram",binding="two"))
                delivery.enqueue(other,"schedule-next",delivery.address(other),"second")
            observed.append("released")
            return dict(live={"feishu":"connected"})
        with patch.object(studio,"destination",read_route),patch.object(studio,"report",probe):
            delivery.flush(self.db)
        self.assertEqual(observed,["locked","released"])
        self.assertFalse(self.posts)
        delivery.flush(self.db)
        self.assertEqual(self.db.execute("SELECT state FROM forwards WHERE id=?",(keep,)).fetchone()[0],"detached")
        self.assertEqual([(p["channel"],p["body"]) for p in self.posts],[("telegram","second")])

    def test_learning_disabled_while_waiting_to_record_first_question(self):
        cid=self.call("chat-new")["id"]
        observed=[]
        def before_insert(sql):
            if sql.startswith("INSERT INTO pending_chat"):
                with self.connect() as other:autolearn.toggle(other,dict(enable="0"))
                observed.append("off")
        self.db.set_trace_callback(before_insert)
        def request(path,*args,**kwargs):
            if "completions" not in path:return dict(status="ok")
            observed.append(args[0]["messages"][0]["content"])
            return {"choices":[{"message":{"content":"answer"}}]},{}
        self.gateway.side_effect=request
        with patch.object(autolearn,"recall",return_value="private hint"),patch.object(autolearn,"defer"):
            self.call("chat-say",id=cid,value="original")
        self.assertEqual(observed,["off","original"])

    def test_recall_ticket_checked_again_before_dispatch(self):
        cfg=studio.config(self.db)
        cfg.update(knowledge=dict(id="extract"),recall=[])
        studio.save(self.db,cfg)
        self.db.commit()
        source=[]
        def request(path,*args,**kwargs):
            if "completions" not in path:return dict(status="ok")
            source.append(args[0]["messages"][0]["content"])
            return {"choices":[{"message":{"content":"answer"}}]},{}
        self.gateway.side_effect=request
        for event in ("unchanged","new_epoch","disabled"):
            def recall(*args,**kwargs):
                with self.connect() as other:
                    if event=="disabled":autolearn.toggle(other,dict(enable="0"))
                    elif event=="new_epoch":
                        changed=studio.config(other)
                        changed["autoLearning"]="second"
                        studio.save(other,changed)
                return "private hint"
            cid=self.call("chat-new")["id"]
            with patch.object(autolearn,"recall",recall),patch.object(autolearn,"defer") as submit:
                self.call("chat-say",id=cid,value="original")
                if event=="unchanged":
                    self.assertIn("private hint",source[-1])
                    submit.assert_called_once()
                else:
                    self.assertEqual(source[-1],"original")
                    submit.assert_not_called()

    def test_preview_bound_to_platform_and_binding(self):
        for wrong in ({},dict(platform="telegram",binding="two"),dict(platform="feishu",binding="old")):
            with self.assertRaises(studio.Issue):self.call("deliver",text="test",**wrong)
        self.assertFalse(self.posts)
        self.call("deliver",text="test",platform="feishu",binding="one")
        self.assertEqual([r["channel"] for r in self.posts],["feishu"])
        self.call("notify",platform="telegram",binding="two")
        with self.assertRaises(studio.Issue):self.call("deliver",text="test",platform="feishu",binding="one")
        self.assertEqual(len(self.posts),1)

    def test_rebind_identity(self):
        self.http.side_effect=None
        self.http.return_value={"tenant_access_token":"fixture"}
        self.values["feishu"]=dict(app="app",user="ou_a",token="old")
        self.call("bind",platform="feishu",app="app",user="ou_a",token="new",binding="one")
        new=studio.config(self.db)
        self.assertEqual(new["notify"],"feishu")
        self.call("bind",platform="feishu",app="app",user="ou_b",token="other",binding=new["bindings"]["feishu"])
        cfg=studio.config(self.db)
        self.assertFalse(cfg["notify"])
        self.assertNotEqual(new["bindings"],cfg["bindings"])
        with self.assertRaises(studio.Issue):self.call("unlink",platform="feishu",binding="one")

    def test_concurrent_qr_issue_older_response_cannot_reclaim_nonce(self):
        from unittest.mock import Mock
        modules={key:Mock() for key in ("qrcode","qrcode.image","qrcode.image.pure")}
        def slower(*args):
            self.http.side_effect=None
            self.http.return_value=dict(qrcode="second",qrcode_img_content="second")
            self.new=self.call("qr")
            return dict(qrcode="first",qrcode_img_content="first")
        self.http.side_effect=slower
        with patch.dict(sys.modules,modules),self.assertRaisesRegex(studio.Issue,"api.qr_invalid"):
            self.call("qr")
        self.assertEqual(list(studio.wxlogin),[self.new["nonce"]])
        self.http.return_value=dict(status="confirmed",ilink_bot_id="a",ilink_user_id="b",bot_token="t")
        self.call("bind",platform="weixin",nonce=self.new["nonce"])
        self.assertTrue(self.call("qr-cancel",nonce=self.new["nonce"])["bound"])
        binding=studio.config(self.db)["bindings"]["weixin"]
        self.call("notify",platform="weixin",binding=binding)
        studio.wxlogin["next"]=["code",studio.wxroot,studio.now()]
        self.http.return_value=dict(status="confirmed",ilink_bot_id="a",ilink_user_id="other",bot_token="t")
        self.call("bind",platform="weixin",nonce="next",binding=binding)
        self.assertFalse(studio.destination(studio.config(self.db)))

    def test_new_bot_same_telegram_user_does_not_inherit(self):
        self.http.side_effect=None
        self.http.return_value=dict(ok=True,result=dict(username="fixture"))
        self.values["telegram"]=dict(user="99",token="11:old")
        self.call("notify",platform="telegram",binding="two")
        self.call("bind",platform="telegram",binding="two",user="99",token="11:new")
        cfg=studio.config(self.db)
        self.assertEqual(cfg["notify"],"telegram")
        self.call("bind",platform="telegram",binding=cfg["bindings"]["telegram"],user="99",token="22:new")
        self.assertFalse(studio.destination(studio.config(self.db)))

    def test_delete_in_progress_prevents_resubmission(self):
        cid=self.call("chat-new")["id"]
        self.db.execute("UPDATE chats SET session='existing' WHERE id=?",(cid,))
        self.db.commit()
        def request(path,*args,**kwargs):
            if kwargs.get("method")=="DELETE":
                with self.assertRaisesRegex(studio.Issue,"api.replying"):
                    self.call("chat-say",id=cid,value="second")
            if "completions" in path:return {"choices":[{"message":{"content":"reply"}}]},{}
            return dict(status="ok")
        self.gateway.side_effect=request
        self.call("chat-delete",id=cid)
        self.assertEqual(self.gateway.call_count,1)

    def test_publish_failure_repairs_from_commit(self):
        self.values["feishu"]=dict(app="app",user="ou_a",token="old")
        self.http.side_effect=None
        self.http.return_value={"tenant_access_token":"fixture"}
        with patch.object(studio,"write",side_effect=OSError()),self.assertRaises((studio.Issue,OSError)):
            self.call("bind",platform="feishu",app="app",user="ou_b",token="new",binding="one")
        self.assertEqual(self.values["feishu"]["user"],"ou_a")
        studio.dbinit(self.db)
        cfg=studio.config(self.db)
        self.assertEqual(cfg["rev"],self.files["job.json"]["rev"])
        self.assertFalse(cfg["notify"])
        self.assertEqual(self.values[self.files["job.json"]["channelRefs"]["feishu"]]["user"],"ou_b")

    def test_gateway_startup_is_not_a_terminal_failure(self):
        cfg={"active":True,"model":{"id":"m"},"rev":"a"}
        self.gateway.return_value=dict(status="degraded",gateway_state="starting",
            readiness={"checks":{"gateway":{"status":"degraded"},"session_store":{"status":"ok"}}})
        starting=studio.report(cfg)
        self.assertFalse(starting["online"])
        self.assertFalse(starting.get("failed"))
        self.assertFalse(starting.get("degraded"))
        self.gateway.return_value=dict(status="ok",gateway_state="running")
        self.assertTrue(studio.passed(cfg))

    def test_native_readiness_during_restart(self):
        cfg={"active":True,"model":{"id":"m"},"rev":"a","profile":{"name":"Test"},"channels":{"telegram":{}}}
        for state,session,model,online in [
            ("draining","ok","ok",False),("running","ok","ok",True),
            ("running","unavailable","ok",False),("running","ok","degraded",False)]:
            self.gateway.return_value=dict(status="ok" if state=="draining" else "degraded",
                gateway_state=state,platforms={"telegram":{"state":"connected"}},
                readiness={"checks":{"session_store":{"status":session},"model":{"status":model},
                    "disk":{"status":"degraded"}}})
            self.assertIs(studio.passed(cfg),online,state)

    def test_session_health_and_recovery(self):
        for state,ok in [("error",False),("ok",True)]:
            self.gateway.return_value=dict(status="degraded",checks={"session_store":{"status":state},"optional":{"status":"error"}})
            cfg={"active":True,"model":{"id":"m"},"rev":"a"}
            self.assertIs(studio.passed(cfg),ok)
            self.assertTrue(studio.report(cfg)["degraded"])
        self.gateway.return_value=dict(status="ok")
        self.assertTrue(studio.passed(cfg))

    def test_chat_waits_for_current_revision(self):
        cid=self.call("chat-new")["id"]
        self.files["status.json"]["rev"]="old"
        with self.assertRaises(studio.Issue):self.call("chat-say",id=cid,value="question")
        self.gateway.assert_not_called()
        self.call("disable")
        with self.assertRaises(studio.Issue):self.call("chat-say",id=cid,value="question")
        self.gateway.assert_not_called()

    def test_pending_first_reply_after_restart(self):
        cid=self.call("chat-new")["id"]
        sid="cogniva-"+cid
        page=dict(session_id=sid,data=[dict(role="user",session_id=sid,content="question")])
        def request(path,*args,**kwargs):
            if "completions" in path:raise TimeoutError()
            if "messages" in path:return page
            return dict(status="ok")
        self.gateway.side_effect=request
        with self.assertRaises((studio.Issue,TimeoutError)):self.call("chat-say",id=cid,value="question")
        self.db=self.connect()
        self.assertTrue(self.call("chat-read",id=cid)["pending"])
        with self.assertRaises(studio.Issue):self.call("chat-say",id=cid,value="question")
        page["data"].append(dict(role="assistant",session_id=sid,content="answer",finish_reason="stop"))
        self.assertEqual(self.call("chat-read",id=cid)["messages"],[dict(question="question",answer="answer")])
        self.assertEqual(self.call("chat-list")["items"][0]["id"],cid)
        self.assertEqual(sum("completions" in c.args[0] for c in self.gateway.call_args_list),1)

    def test_refused_connection_does_not_block_retry(self):
        from urllib.error import URLError
        cid=self.call("chat-new")["id"]
        def gateway(path,*args,**kwargs):
            if "completions" in path:
                return {"choices":[{"message":{"content":"answer"}}]}, {}
            return dict(status="ok")
        self.gateway.side_effect=gateway
        self.call("chat-say",id=cid,value="first")
        def refused(path,*args,**kwargs):
            if "completions" in path:raise URLError(ConnectionRefusedError(10061))
            return gateway(path,*args,**kwargs)
        self.gateway.side_effect=refused
        with self.assertRaisesRegex(studio.Issue,"api.operation_failed"):
            self.call("chat-say",id=cid,value="second")
        self.assertFalse(studio.pending_reply(self.db,cid))
        self.gateway.side_effect=gateway
        self.assertEqual(self.call("chat-say",id=cid,value="second")["answer"],"answer")

    def test_second_reply_timeout_requires_the_exact_next_native_turn(self):
        cid=self.call("chat-new")["id"]
        sid="cogniva-"+cid
        def row(role,content,**extra):
            return dict(role=role,session_id=sid,content=content,**extra)
        first=[row("user","same question"),row("assistant","first answer",finish_reason="stop")]
        second=[first[0],row("assistant","second answer",finish_reason="stop")]
        transcript=first[:]
        requests=[]
        def gateway(path,*args,**kwargs):
            if "completions" in path:
                requests.append(args[0]["messages"][0]["content"])
                if len(requests)==2:raise TimeoutError()
                return {"choices":[{"message":{"content":"first answer"}}]}, {"X-Hermes-Session-Id":sid}
            if "messages?" in path:return dict(session_id=sid,data=transcript)
            return dict(status="ok")
        self.gateway.side_effect=gateway
        self.call("chat-say",id=cid,value="same question")
        with self.assertRaisesRegex(studio.Issue,"api.reply_pending"):
            self.call("chat-say",id=cid,value="same question")
        self.db=self.connect()
        for visible in (first,first+second[:1],first+second[:1]+[dict(second[1],session_id="other")],
                        [first[0],dict(first[1],content="different old answer"),*second]):
            transcript[:]=visible
            self.assertTrue(self.call("chat-read",id=cid)["pending"])
        with self.assertRaisesRegex(studio.Issue,"api.reply_pending"):
            self.call("chat-say",id=cid,value="same question")
        transcript[:]=first+second
        # A regular history read begun before the send must leave the
        # pending turn to the recovery path, even if native data is now visible.
        chat=self.db.execute("SELECT * FROM chats WHERE id=?",(cid,)).fetchone()
        self.assertFalse(studio.sync_chat(self.db,chat,""))
        for _ in range(2):
            result=self.call("chat-read",id=cid)
            self.assertFalse(result["pending"])
            self.assertEqual([m["answer"] for m in result["messages"]],["first answer","second answer"])
        self.assertEqual(requests,["same question","same question"])

    def test_crash_before_channel_commit_cleans_only_staged_ref(self):
        self.http.side_effect=None
        self.http.return_value={"tenant_access_token":"fixture"}
        self.values["feishu"]=dict(app="app",user="ou_a",token="old")
        def stage(key,value=None,erase=False):
            result=self.vault(key,value,erase)
            if value:raise SystemExit()
            return result
        with patch.object(studio,"vault",stage),self.assertRaises(SystemExit):
            self.call("bind",platform="feishu",app="app",user="ou_b",token="new",binding="one")
        self.assertEqual(len(self.values),2)
        studio.dbinit(self.db)
        self.assertEqual(list(self.values),["feishu"])
        self.assertEqual(studio.destination(studio.config(self.db)),"feishu:one")

    def test_upgrade_does_not_forward_legacy_delegations(self):
        self.db.executescript("""
            CREATE TABLE forwards(id TEXT PRIMARY KEY,route TEXT,state TEXT,text TEXT,marker TEXT,
                                  created INTEGER,changed INTEGER,resume TEXT);
            INSERT INTO forwards VALUES('first','feishu:one','waiting','old','','1','1',NULL);
            INSERT INTO forwards VALUES('plan','feishu:one','waiting','planned','','2','2',NULL);
            CREATE TABLE occurrences(notices TEXT);
            INSERT INTO occurrences VALUES('plan');
        """)
        delivery.recover(self.db)
        delivery.enqueue(self.db,"member-old-message","feishu:one","unverified")
        with patch.object(studio,"handle",return_value={"ok":True}) as send:
            delivery.flush(self.db)
            send.assert_called_once()
            self.assertEqual(send.call_args.args[-1]["text"],"planned")
        self.assertEqual(self.db.execute("SELECT state FROM forwards WHERE id='first'").fetchone()[0],"detached")

    def test_no_implicit_reply_route(self):
        self.assertEqual(delivery.address(self.db),"feishu:one")
        self.assertFalse(delivery.reply_address(self.db))

    def test_closed_setup_and_config_commit_together(self):
        self.db.execute("UPDATE owner SET step='profile'")
        self.db.commit()
        with patch.object(studio,"write",side_effect=OSError()),self.assertRaises(studio.Issue),self.db:
            studio.handle(self.db,{"step":"profile"},"profile",dict(name="New"))
        self.assertEqual(studio.config(self.db)["profile"]["name"],"New")
        self.assertEqual(self.db.execute("SELECT step FROM owner").fetchone()[0],"model")

    def test_restart_can_wait_for_storage(self):
        self.values["feishu"]=dict(user="old")
        with patch.object(studio,"write",side_effect=OSError()):
            with self.assertRaises(studio.Issue):self.call("unlink",platform="feishu",binding="one")
            studio.dbinit(self.db)
        self.assertIn("feishu",self.values)
        self.assertFalse(studio.config(self.db)["notify"])
        self.call("restart")
        self.assertNotIn("feishu",self.files["job.json"]["channels"])
        self.assertNotIn("feishu",self.values)

    def test_unpublished_disable_is_not_confirmed_stopped(self):
        with patch.object(studio,"write",side_effect=OSError()),self.assertRaisesRegex(studio.Issue,"api.runtime_pending"):
            self.call("disable")
        status=self.call("status")
        self.assertEqual(status["stage"],"api.runtime_pending")
        self.assertTrue(status["failed"])
        self.assertFalse(studio.passed(studio.config(self.db)))
        studio.dbinit(self.db)
        self.assertFalse(self.files["job.json"]["active"])
        self.assertTrue(studio.passed(studio.config(self.db)))

    def test_delayed_selection_of_forgotten_reference(self):
        cfg=studio.config(self.db)
        cfg["refs"]={"spare":{"url":studio.providers["DeepSeek"]}}
        studio.save(self.db,cfg)
        self.db.commit()
        self.values["spare"]="fixture"
        def forget(*args):
            with self.connect() as other:studio.handle(other,dict(step="home"),"forget",dict(ref="spare"))
        with patch.object(studio,"verify_compatible",forget),self.assertRaises(studio.Issue):
            self.call("model",provider="DeepSeek",model="new",ref="spare")
        self.assertFalse(studio.config(self.db)["refs"])
        self.assertEqual(studio.config(self.db)["model"]["id"],"old")

    def test_capabilities_and_health_match_runtime(self):
        cfg=studio.config(self.db)
        self.files["chat-options.json"]=dict(provider="custom",rev="previous",choices={"old":{}})
        self.assertEqual(studio.chat_options(cfg),{})
        self.files["chat-options.json"]["rev"]="a"
        self.assertEqual(studio.chat_options(cfg),{"old":{}})
        for payload in ({"error":"down"},{"status":"ok","platforms":None},
                        {"status":"degraded","session_store":False},{"status":"degraded"}):
            self.gateway.return_value=payload
            self.assertFalse(studio.report(cfg)["online"])

    def test_first_empty_response_and_manual_discard(self):
        cid=self.call("chat-new")["id"]
        def request(path,*args,**kwargs):
            if "completions" in path:return {"choices":[]},{}
            return dict(status="ok")
        self.gateway.side_effect=request
        with self.assertRaisesRegex(studio.Issue,"api.reply_pending"):self.call("chat-say",id=cid,value="private phrase")
        listing=self.call("chat-list")
        self.assertNotIn("private phrase",json.dumps(listing))
        self.assertEqual([c["id"] for c in listing["pending"]],[cid])
        self.assertEqual(self.call("chat-list",persona="workbench")["pending"],[])
        self.call("chat-delete",id=cid)
        self.assertEqual(self.call("chat-list")["pending"],[])
        self.assertEqual(self.gateway.call_args.kwargs["method"],"DELETE")

    def test_staged_qr_cancel_does_not_replace_account(self):
        studio.wxlogin["code"]=["code",studio.wxroot,studio.now()]
        self.http.side_effect=None
        self.http.return_value=dict(status="confirmed",ilink_bot_id="owner",ilink_user_id="peer",bot_token="sample")
        def stage(key,value=None,erase=False):
            self.vault(key,value,erase)
            if value:self.call("qr-cancel",nonce="code")
        with patch.object(studio,"vault",stage),self.assertRaises(studio.Issue):
            self.call("bind",platform="weixin",nonce="code")
        self.assertFalse(self.values)
        self.assertNotIn("weixin",studio.config(self.db)["channels"])

    def test_runner_recipient_matches_current_job_only(self):
        cfg=studio.config(self.db)
        self.files["job.json"]=cfg
        packet=dict(channel="feishu",nonce="n",body="text",rev="a",binding="one",until=studio.now()+5)
        with patch.multiple(engine,revision="a",proc=object(),write=self.write,read=self.files.get),patch.object(engine.subprocess,"run") as send:
            send.return_value.stdout=b'{"success":true}'
            send.return_value.returncode=0
            for binding,rev in [("stale","a"),("one","b"),("one","a")]:
                packet["binding"]=binding
                self.files["job.json"]={**cfg,"rev":rev}
                engine.attempt(cfg,packet,dict(FEISHU_ALLOWED_USERS="peer"))
                self.assertEqual(self.files["sent.json"]["ok"],(binding,rev)==("one","a"))
            send.assert_called_once()
            self.assertIn("feishu:peer",send.call_args.args[0])

    def test_expired_outbox_not_sent(self):
        packet=dict(channel="feishu",nonce="n",body="text",rev="a",binding="one",until=1)
        with patch.multiple(engine,revision="a",proc=object(),write=self.write),patch.object(engine.subprocess,"run") as send:
            engine.attempt(studio.config(self.db),packet,dict(FEISHU_ALLOWED_USERS="peer"))
            send.assert_not_called()

if __name__=="__main__":unittest.main()
