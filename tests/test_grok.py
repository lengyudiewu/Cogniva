"""Grok Bot contracts exercised without model, public host, or webhook."""
import io
import json
import sqlite3
import uuid
import unittest
from pathlib import Path
import sys
from unittest.mock import Mock,patch
from contextlib import nullcontext
from urllib.error import HTTPError

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/"ops"),str(root)]
import app,cloud,studio,locker

origin="https://example.invalid"
prefix="companies/test/"
native_management=cloud.management
uid=lambda:str(uuid.uuid4())

class GrokBoard:
    def __init__(self):
        self.bots={}
        self.flags={}
        self.issues={}
        self.comments={}
        self.verifies=self.retries=0

    def __call__(self,path,data=None,method=None):
        if path=="instance/settings/experimental":
            if method=="PATCH":self.flags.update(data)
            return self.flags
        if path==prefix+"grok-invitations":
            for b in self.bots.values():
                if b["phase"]!="ready":return {"agent":b["agent"]}
            if not data:return None
            assert self.flags["enableGrokBot"] and self.flags["enableNativeRunner"]
            agent=dict(id=uid(),**data)
            self.bots[agent["id"]]=dict(agent=agent,binding=uid(),exchange=uid(),phase="new",revision=0)
            return {"agent":agent}
        if path.startswith(prefix+"agents/"):
            agent,endpoint,*action=path[len(prefix+"agents/"):].split("/")
            assert endpoint=="grok-binding"
            b=self.bots[agent]
            if action==["routine"]:
                assert method=="PUT" and data["bindingId"]==b["binding"]
                assert data["expectedRevision"]==b["revision"] and data["botName"]==b["agent"]["botName"]
                assert data["webhookUrl"]=="https://example.invalid/mock" and data["webhookKey"]=="fixture-key"
                b.update(phase="verify",revision=b["revision"]+1)
                return {}
            if action==["verify"]:
                assert data["bindingId"]==b["binding"] and uuid.UUID(data["requestId"])
                self.verifies+=1
                b["phase"]="checking"
                return {}
            if action==["retry"]:
                assert data==dict(correlationId=b["exchange"]) and b["phase"]=="rejected"
                self.retries+=1
                b["phase"]="checking"
                return {}
            assert not action
            if data is not None:
                b["phase"]="pairing"
                return dict(instructions="Connect Grok Bot in Paperclip.",pairingCode="EXAMPLE",expiresAt="2030-01-01T09:30:00Z")
            phase=b["phase"]
            state={"checking":"accepted","rejected":"rejected","ready":"acknowledged","recovery":"unknown"}.get(phase)
            last=dict(id=b["exchange"],kind="verify",status=state,httpStatus=200 if state=="accepted" else None,
                      expiresAt="2099-01-01T00:00:00Z",acknowledgedAt="2020-01-01T00:00:00Z" if phase=="ready" else None)
            last.update(b.get("last",{}))
            routine=dict(recoveryNeeded=phase=="recovery",bindingId=b.get("routineBinding",b["binding"]),configured=True,revision=b["revision"],
                         verified=phase=="ready",lastExchange=last if last.get("status") else None) if b["revision"] else None
            binding=dict(id=b["binding"],companyId="test",agentId=agent,providerKind="grok_bot",status=phase if phase in ("ready","pairing") else "connected",
                         connected=phase not in ("new","pairing"),wakeVerified=phase=="ready",routine=routine)
            binding.update(b.get("subject",{}))
            return dict(enabled=b.get("enabled",True),resourceUrl=origin+"/mcp/runner",agentLifecycleState=b.get("lifecycle","ready"),
                        recoveryNeeded=phase=="recovery",canConfigureConnection=True,
                        binding=binding if phase!="new" else None)
        if path==prefix+"issues":
            assert self.bots[data["assigneeAgentId"]]["phase"]=="ready"
            key=uid()
            self.issues[key]=dict(**data,id=key,companyId="test",identifier="COG-"+str(len(self.issues)+1),createdByUserId="owner")
            self.comments[key]=[]
            return self.issues[key]
        if path.startswith(prefix+"issues?assigneeAgentId="):
            agent=path.split("=",1)[1].split("&")[0]
            return [v for v in self.issues.values() if v["assigneeAgentId"]==agent]
        if path.startswith("issues/"):
            _,key,*route=path.split("/")
            i=self.issues[key]
            if not route:return i
            if route==["runs?view=recent"]:return []
            if route==["comments?order=asc"]:return self.comments[key]
            if route==["comments"]:
                assert data["reopen"]==(i["status"]=="done")
                i["status"]="in_progress"
                c=dict(id=uid(),issueId=key,companyId="test",body=data["body"],authorUserId="owner")
                self.comments[key].append(c)
                return c
        raise AssertionError(path)

    def reply(self,key,text):
        self.issues[key]["status"]="done"
        self.comments[key].append(dict(id=uid(),body=text,authorAgentId=self.issues[key]["assigneeAgentId"]))

def setup(db):
    db.execute("CREATE TABLE external_members(kind TEXT PRIMARY KEY,agent TEXT,name TEXT)")
    cloud.delivery_schema(db)

class Grok(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        setup(self.db)
        import delivery
        self.enterContext(patch.object(delivery,"reply_address",side_effect=delivery.address,create=True))
        # These fixtures have no native tool profile. Grant contracts live in test_pair_tools.
        self.enterContext(patch.object(cloud,"bind_tools",return_value=None))
        self.enterContext(patch.object(cloud,"read",return_value=dict(hermes="hermes",company="test")))
        self.enterContext(patch.object(cloud.desktop,"vault",return_value=dict(agent="hermes",company="test",token="fixture")))
        def assistant(c,path,data=None):
            result=self.pc(path,data)
            if data and path==prefix+"issues":result.update(createdByAgentId=c["agent"],createdByUserId=None)
            elif data and path.endswith("/comments"):result.update(authorAgentId=c["agent"],authorUserId=None)
            return result
        self.enterContext(patch.object(cloud.desktop,"pc",side_effect=assistant))
        self.pc=GrokBoard()
        for p in (patch.object(cloud,"ORIGIN",origin),patch.object(cloud,"management",return_value=(prefix,self.pc)),
                  patch.object(studio,"config",return_value={"notify":"demo"})):
            p.start();self.addCleanup(p.stop)
        self.web=lambda op,**d:cloud.handle(self.db,op,dict(provider="grok",**d))
        self.assist=lambda op,**d:cloud.for_assistant(self.db,op,d)
        self.a=self.web("invite",name="North")["agent"]
        self.phase=lambda p:self.pc.bots[self.a].update(phase=p)

    def target(self,bot=None):
        bot=bot or self.a
        return dict(bot=bot,binding=self.pc.bots[bot]["binding"])

    def configure(self,bot):
        self.pc.bots[bot]["phase"]="routine"
        response=self.web("routine",**self.target(bot),revision="0",url=origin+"/mock",key="fixture-key")
        self.assertNotIn("fixture-key",str(response))
        self.assertEqual(response["phase"],"verify")
        self.assertEqual(self.web("verify",**self.target(bot),revision=1)["phase"],"checking")
        self.pc.bots[bot]["phase"]="ready"

    def test_verify_revision_required_even_for_old_dialogs(self):
        self.configure(self.a)
        self.phase("verify")
        with self.assertRaisesRegex(cloud.Problem,"api.setup_changed"):
            self.web("verify",**self.target())
        with self.assertRaisesRegex(cloud.Problem,"api.setup_changed"):
            self.web("routine",**self.target(),url=origin+"/mock",key="fixture-key")
        for stale in (None,True,1.0,"","01",0,2,"0","2"):
            with self.subTest(stale=stale),self.assertRaises(cloud.Problem):
                self.web("verify",**self.target(),revision=stale)
        self.assertEqual(self.pc.verifies,1)
        self.assertEqual(self.web("verify",**self.target(),revision="1")["grokWake"],"delivered")
        self.assertEqual(self.web("verify",**self.target(),revision=1)["phase"],"checking")
        self.assertEqual(self.web("verify",**self.target(),revision=1)["phase"],"checking")
        self.assertEqual(self.pc.verifies,2)

    def test_same_native_verification_intent_across_dialogs(self):
        self.configure(self.a)
        bot=self.pc.bots[self.a]
        posted=[]
        def call(path,data=None,method=None):
            if path.endswith("/verify"):
                posted.append(data["requestId"])
                return {}  # Both pages observed the same snapshot.
            return self.pc(path,data,method)
        with patch.object(cloud,"management",return_value=(prefix,call)):
            self.phase("verify")
            for rev in ("1",1):
                self.web("verify",**self.target(),revision=rev)
            self.assertEqual(posted[0],posted[1])
            bot["last"]=dict(status="cancelled")
            self.web("verify",**self.target(),revision=1)
            bot.update(revision=2,last={})
            self.web("verify",**self.target(),revision=2)
            bot["binding"]=uid()
            self.web("verify",**self.target(),revision=2)
            self.assertEqual(len(set(posted)),4)

    def test_busy_mutations_fail_without_queueing_or_dispatch(self):
        self.configure(self.a)
        self.phase("verify")
        with cloud._grok_change:
            with self.assertRaisesRegex(cloud.Problem,"api.connection_changed"):
                self.web("verify",**self.target(),revision=1)
            with self.assertRaisesRegex(cloud.Problem,"api.connection_changed"):
                self.web("routine",**self.target(),revision=1,url=origin+"/mock",key="fixture-key")
            self.assertEqual(self.web("state")["phase"],"verify")
        self.assertEqual(self.pc.verifies,1)
        self.assertEqual(self.pc.bots[self.a]["revision"],1)

    def test_stages(self):
        self.assertEqual(self.web("state")["phase"],"pairing")
        self.phase("routine")
        with self.assertRaises(cloud.Problem):self.web("verify",**self.target(),revision=1)
        self.configure(self.a)
        for phase in ["checking","rejected","recovery","ready"]:
            self.phase(phase)
            self.assertEqual(self.web("state")["phase"],phase)
            if phase!="ready":
                with self.assertRaises(cloud.Problem):self.web("send",prompt="Test")
        self.phase("checking")
        self.web("verify",**self.target(),revision=1)
        self.assertEqual(self.pc.verifies,1)
        self.phase("recovery")
        with self.assertRaises(cloud.Problem):self.web("verify",**self.target(),revision=1)
        self.assertFalse(self.pc.issues)
        self.assertNotIn("fixture-key","".join(self.db.iterdump()))

    def test_authenticated_ack_waits_for_lifecycle(self):
        self.configure(self.a)
        bot=self.pc.bots[self.a]
        bot["lifecycle"]="verifying"
        for op in ("state","verify","verify"):
            state=self.web(op,**self.target(),revision=1)
            self.assertEqual((state["phase"],state["grokWake"]),("checking","acknowledged"))
            self.assertNotIn(bot["exchange"],json.dumps(state))
        with self.assertRaises(cloud.Problem):self.web("send",prompt="Too early")
        self.assertFalse(self.pc.issues)
        self.assertEqual(self.pc.verifies,1)
        bot["lifecycle"]="unknown"
        self.assertEqual(self.web("state")["phase"],"error")
        bot["lifecycle"]="ready"
        self.assertEqual(self.web("state")["phase"],"ready")

    def test_only_native_current_verify_reports_progress(self):
        self.configure(self.a)
        self.phase("checking")
        bot=self.pc.bots[self.a]
        for status,stage in (("prepared","sending"),("sending","sending"),("accepted","delivered")):
            bot["last"]={"status":status,"httpStatus":200 if status=="accepted" else None}
            s=self.web("verify",**self.target(),revision=1)
            self.assertEqual((s["phase"],s["grokWake"]),("checking",stage))
            with self.assertRaises(cloud.Problem):self.web("routine",**self.target(),revision="1",url=origin+"/mock",key="fixture-key")
        for change in (dict(expiresAt="2000-01-01T00:00:00Z"),dict(expiresAt=None),dict(httpStatus=202),
                       dict(status="unknown"),dict(kind="mailbox_updated"),dict(status="malformed")):
            bot["last"]=change
            s=self.web("state")
            self.assertNotIn("grokWake",s)
            self.assertNotEqual(s["phase"],"ready")
            with self.assertRaises(cloud.Problem):self.web("verify",**self.target(),revision=1)
        self.assertEqual(self.pc.verifies,1)

    def test_invalid_or_recovered_ack_is_not_success(self):
        self.configure(self.a)
        bot=self.pc.bots[self.a]
        for change in (dict(acknowledgedAt=None),dict(expiresAt="1999-01-01T00:00:00Z"),dict(status="rejected")):
            bot["last"]=change
            self.assertEqual(self.web("state")["phase"],"error")
            self.assertNotIn("grokWake",self.web("state"))
        bot["last"]=dict(kind="mailbox_updated")
        self.assertEqual(self.web("state")["phase"],"ready")
        self.assertNotIn("grokWake",self.web("state"))
        self.phase("verify")
        for kind,status in (("verify","cancelled"),("verify","acknowledged"),("mailbox_updated","rejected")):
            bot["last"]=dict(status=status,kind=kind)
            s=self.web("state")
            self.assertEqual(s["phase"],"verify")
            self.assertNotIn("grokWake",s)
        self.assertEqual(self.pc.verifies,1)

    def test_wrong_target_stale_and_recovery_do_not_dispatch(self):
        self.configure(self.a)
        self.phase("verify")
        bot=self.pc.bots[self.a]
        for change in (dict(agentId=uid()),dict(companyId=uid()),dict(providerKind="openai_dot")):
            bot["subject"]=change
            with self.assertRaises(cloud.Problem):self.web("verify",**self.target(),revision=1)
        bot["subject"]={}
        bot["routineBinding"]=uid()
        with self.assertRaises(cloud.Problem):self.web("verify",**self.target(),revision=1)
        bot.pop("routineBinding")
        for target in ({},dict(bot=self.a),dict(bot=self.a,binding=uid())):
            with self.assertRaises(cloud.Problem):self.web("verify",**target)
        self.phase("recovery")
        with self.assertRaises(cloud.Problem):self.web("verify",**self.target(),revision=1)
        self.assertEqual(self.pc.verifies,1)
        self.phase("rejected")
        attempt=self.web("state")["grokAttempt"]
        self.web("verify",**self.target(),revision=1,grokAttempt=attempt)
        self.assertEqual(self.pc.retries,1)
        self.assertEqual(self.pc.verifies,1)

    def test_late_verify_is_not_a_retry(self):
        self.configure(self.a)
        self.phase("rejected")
        bot=self.pc.bots[self.a]
        def verify(**data):return self.web("verify",**self.target(),revision="1",**data)
        # Another page just triggered a 403 after both pages saw verify.
        first=verify()
        self.assertEqual(self.pc.retries,0)
        self.assertEqual(first["phase"],"rejected")
        attempt=first["grokAttempt"]
        self.assertIsInstance(attempt,str)
        self.assertTrue(attempt)
        self.assertNotIn(bot["exchange"],json.dumps(first))
        for stale in (None,False,0,[],{},"",bot["exchange"],attempt+"!"):
            self.assertEqual(verify(grokAttempt=stale)["grokAttempt"],attempt)
        self.assertEqual(self.pc.retries,0)
        self.assertNotIn("grokAttempt",verify(grokAttempt=attempt))
        self.assertEqual(self.pc.retries,1)
        # The retry itself is rejected. The other page still shows rejection one.
        bot.update(phase="rejected",exchange=uid())
        latest=verify(grokAttempt=attempt)["grokAttempt"]
        self.assertNotEqual(latest,attempt)
        self.assertEqual(verify()["grokAttempt"],latest)
        self.assertEqual(self.pc.retries,1)
        self.assertEqual(verify(grokAttempt=latest)["grokWake"],"delivered")
        self.assertEqual((self.pc.verifies,self.pc.retries),(1,2))

    def test_retry_cannot_turn_into_new_verification(self):
        self.configure(self.a)
        bot=self.pc.bots[self.a]
        self.phase("rejected")
        attempt=self.web("state")["grokAttempt"]
        for change in (dict(revision=2),dict(binding=uid())):
            bot.update(change)
            s=self.web("verify",**self.target(),revision=bot["revision"],grokAttempt=attempt)
            self.assertNotEqual(s["grokAttempt"],attempt)
            attempt=s["grokAttempt"]
        for phase in ("verify","checking","ready","recovery"):
            self.phase(phase)
            self.assertNotIn("grokAttempt",self.web("state"))
            if phase!="recovery":
                s=self.web("verify",**self.target(),revision=2,grokAttempt=attempt)
                self.assertEqual(s["phase"],phase)
        self.assertEqual((self.pc.verifies,self.pc.retries),(1,0))


    def test_shared_and_explicit_routing(self):
        self.configure(self.a)
        b=self.web("invite",add="1",name="Dispatch",route="shared")["agent"]
        self.configure(b)
        auto=self.assist("grok_send",prompt="To dispatch")
        self.assertTrue(self.web("state",bot=b)["shared"])
        self.assertEqual(self.web("list",bot=b)["items"][0]["id"],auto["id"])
        direct=self.assist("grok_send",bot=self.a,prompt="North only")
        self.assertEqual(self.web("list",bot=self.a)["items"][0]["id"],direct["id"])
        with self.assertRaises(cloud.Problem):self.assist("grok_send",id=auto["id"],prompt="Continue")

    def test_missing_pending_invitation_cannot_create_another_bot(self):
        self.phase("new")
        writes=[]
        def api(path,data=None,method=None):
            if data is not None:writes.append(path)
            if path==prefix+"grok-invitations" and data is None:return None
            return self.pc(path,data,method)
        with patch.object(cloud,"management",return_value=(prefix,api)):
            with self.assertRaisesRegex(cloud.Problem,"api.connection_changed"):
                self.web("invite",bot=self.a,binding="")
        self.assertEqual(writes,[])

    def test_resume_second_pending_by_identity_without_new_binding(self):
        # Imported identities may share a name even if the UI prevents new duplicates.
        self.phase("ready")
        other=self.web("invite",add="1",name="South")["agent"]
        self.db.execute("UPDATE external_members SET name='Same'")
        self.phase("pairing")
        before={k:v["binding"] for k,v in self.pc.bots.items()}
        for key in (other,self.a):
            state=self.web("state",bot=key)
            self.assertTrue(state["hasGuide"])
            self.assertEqual(self.web("guide",bot=key)["binding"],before[key])
            self.assertEqual(self.web("invite",bot=key,binding="")["binding"],before[key])
        self.assertEqual(before,{k:v["binding"] for k,v in self.pc.bots.items()})
        with self.assertRaises(cloud.Problem):self.web("guide",bot=uid())
        self.assertEqual(self.pc.verifies+self.pc.retries,0)

    def test_multiple(self):
        self.configure(self.a)
        b=self.web("invite",add="1",name="South")["agent"]
        self.configure(b)
        self.assertEqual(len(self.assist("grok_list")["bots"]),2)
        with self.assertRaises(cloud.Problem):self.assist("grok_send",prompt="test")
        t=self.web("send",bot=b,prompt="South only")
        self.assertFalse(self.web("list",bot=self.a)["items"])
        self.pc.reply(t["id"],"South reply")
        for op in ("read","send"):
            with self.assertRaises(cloud.Problem):self.web(op,bot=self.a,id=t["id"],prompt="test")
        self.web("send",bot=b,id=t["id"],prompt="Continue")
        self.assertEqual(len(self.pc.issues),1)
        self.assertEqual(self.assist("grok_read",bot=b,id=t["id"])["messages"][-1]["text"],"Continue")
        self.assertFalse(self.db.execute("SELECT 1 FROM dot_delivery").fetchone())

    def test_unavailable_bot_leaves_other_choices_visible(self):
        self.configure(self.a)
        b=self.web("invite",add="1",name="South",route="shared")["agent"]
        self.configure(b)
        self.pc.bots[self.a]["enabled"]=False
        disabled=self.web("state",bot=self.a)
        self.assertEqual((disabled["phase"],disabled["agent"],disabled["sharedBot"]),("disabled",self.a,b))
        self.assertEqual({bot["id"] for bot in disabled["bots"]},{self.a,b})
        self.db.execute("INSERT INTO member_revocations VALUES(?,?,?,NULL)",
                        (self.a,"test",self.target()["binding"]))
        revoking=self.web("state",bot=self.a)
        self.assertTrue(revoking["cleanup"])
        self.assertEqual(revoking["bots"],disabled["bots"])
        self.assertEqual(self.web("state",bot=b)["phase"],"ready")

    def test_binding_read_failure_still_offers_other_bots(self):
        self.configure(self.a)
        b=self.web("invite",add="1",name="South")["agent"]
        self.configure(b)
        session=Mock()
        session.exists.return_value=True
        session.read_text.return_value=json.dumps(dict(origin=origin,company="test",cookie="fixture"))
        for status in (None,404,500,403):
            with self.subTest(status=status):
                calls=[]

                def native(req,timeout):
                    self.assertEqual(req.get_method(),"GET")
                    path=req.full_url.split("/api/",1)[1]
                    calls.append(path)
                    if path==prefix+"agents/"+self.a+"/grok-binding":
                        if status is None:raise TimeoutError
                        raise HTTPError(req.full_url,status,"fixture",None,None)
                    response=io.StringIO(json.dumps(self.pc(path)))
                    response.status=200
                    return response

                with patch.object(cloud,"management",native_management),patch.object(cloud,"SESSION",session), \
                     patch.object(cloud,"build_opener") as opener:
                    opener.return_value.open.side_effect=native
                    for selector in ({},{"bot":self.a}):
                        if status==403:
                            with self.assertRaisesRegex(cloud.Problem,"api.paperclip_forbidden"):self.web("state",**selector)
                            continue
                        result=self.web("state",**selector)
                        self.assertEqual((result["phase"],result["agent"],result["reason"]),
                                         ("error",self.a,"api.paperclip_read"))
                        self.assertEqual([bot["id"] for bot in result["bots"]],[self.a,b])
                        self.assertNotIn("revision",result)
                    self.assertEqual(self.web("state",bot=b)["phase"],"ready")
                    if status!=403:
                        with self.assertRaises(TimeoutError if status is None else cloud.Problem):
                            cloud.handle(self.db,"state",dict(provider="grok",bot=self.a),include_roster=False)
                self.assertEqual(len(calls),3 if status==403 else 4)

    def test_no_overwrite(self):
        self.configure(self.a)
        with self.assertRaises(cloud.Problem):self.web("invite",add="1",name="north")
        with self.assertRaises(cloud.Problem):self.web("routine",bot=self.a,url=origin+"/mock",key="fixture-key",revision="1",binding=uid())
        self.assertEqual(len(self.pc.bots),1)
        self.assertEqual(self.web("state")["phase"],"ready")

    def test_routine_revision(self):
        self.configure(self.a)
        with self.assertRaises(cloud.Problem):self.web("routine",**self.target(),url=origin+"/mock",key="fixture-key",revision="0")
        self.assertEqual(self.web("routine",**self.target(),url=origin+"/mock",key="fixture-key",revision="1")["revision"],2)
        self.assertEqual(len(self.pc.bots),1)

    def test_hermes_notify(self):
        self.configure(self.a)
        task=self.assist("grok_send",prompt="X update")
        self.pc.reply(task["id"],"Original 1")
        with patch.object(studio,"handle") as send,patch.object(studio,"report",return_value={}) as report:
            cloud.deliver_ready(self.db);send.assert_not_called()
            report.return_value={"live":{"demo":"connected"}}
            cloud.deliver_ready(self.db);cloud.deliver_ready(self.db)
            send.assert_called_once()
            self.assist("grok_send",id=task["id"],prompt="Continue")
            self.pc.reply(task["id"],"Original 2")
            cloud.deliver_ready(self.db);cloud.deliver_ready(self.db)
            self.assertEqual([a.args[3]["text"] for a in send.call_args_list],["Original 1","Original 2"])

    def test_migration(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE dot_delivery(issue TEXT PRIMARY KEY,after_id TEXT,target TEXT)")
        db.execute("INSERT INTO dot_delivery VALUES('keep','msg','demo')")
        cloud.delivery_schema(db);cloud.delivery_schema(db)
        self.assertEqual(db.execute("SELECT * FROM dot_delivery").fetchall(),[("keep","msg","demo","")])

    def test_assistant_endpoint(self):
        self.configure(self.a)
        def invoke(action,token="local",**data):
            raw=json.dumps(dict(action=action,**data)).encode()
            env=dict(PATH_INFO="/api/desktop/hermes",HTTP_HOST="web:8080",REQUEST_METHOD="POST",
                     HTTP_X_ASSISTANT=token,CONTENT_LENGTH=str(len(raw)))
            env["wsgi.input"]=io.BytesIO(raw)
            codes=[]
            body=b"".join(app.app(env,lambda status,headers:codes.append(status)))
            return codes[0].split()[0],json.loads(body)
        with patch.object(app,"connect",side_effect=lambda:nullcontext(self.db)),patch.object(locker,"desktop_key",return_value="local"):
            self.assertEqual(invoke("grok_send","wrong",prompt="test")[0],"403")
            self.assertEqual(invoke("grok_list")[1]["items"],[])
            code,task=invoke("grok_send",prompt="test")
            self.assertEqual(code,"200")
            self.pc.reply(task["id"],"Answer")
            self.assertEqual(invoke("grok_read",id=task["id"])[1]["messages"][-1]["text"],"Answer")
            self.assertNotEqual(invoke("grok_invite")[0],"200")

