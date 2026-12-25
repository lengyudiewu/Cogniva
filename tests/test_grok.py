"""Grok Bot contracts exercised without model, public host, or webhook."""
import io
import json
import sqlite3
import uuid
import unittest
from pathlib import Path
import sys
from unittest.mock import patch
from contextlib import nullcontext

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/"ops"),str(root)]
import app,cloud,studio,locker

origin="https://example.invalid"
prefix="companies/test/"
uid=lambda:str(uuid.uuid4())

class GrokBoard:
    def __init__(self):
        self.bots={}
        self.flags={}
        self.issues={}
        self.comments={}
        self.verifies=0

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
            self.bots[agent["id"]]=dict(agent=agent,binding=uid(),phase="new",revision=0)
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
            assert not action
            if data is not None:
                b["phase"]="pairing"
                return dict(instructions="Connect Grok Bot in Paperclip.",pairingCode="EXAMPLE",expiresAt="2030-01-01T09:30:00Z")
            phase=b["phase"]
            state={"checking":"accepted","rejected":"rejected","ready":"acknowledged","recovery":"unknown"}.get(phase)
            routine=dict(configured=True,revision=b["revision"],verified=phase=="ready",
                         lastExchange=dict(kind="verify",status=state) if state else None) if b["revision"] else None
            binding=dict(id=b["binding"],status=phase if phase in ("ready","pairing") else "connected",
                         connected=phase not in ("new","pairing"),wakeVerified=phase=="ready",routine=routine)
            return dict(enabled=True,resourceUrl=origin+"/mcp/runner",agentLifecycleState="ready",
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
            if route==["comments?order=asc"]:return self.comments[key]
            if route==["comments"]:
                assert data["reopen"]==(i["status"]=="done")
                i["status"]="in_progress"
                c=dict(id=uid(),body=data["body"],authorUserId="owner")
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
        self.pc=GrokBoard()
        for p in (patch.object(cloud,"ORIGIN",origin),patch.object(cloud,"management",return_value=(prefix,self.pc)),
                  patch.object(studio,"config",return_value={"notify":"demo"})):
            p.start();self.addCleanup(p.stop)
        self.web=lambda op,**d:cloud.handle(self.db,op,dict(provider="grok",**d))
        self.assist=lambda op,**d:cloud.for_assistant(self.db,op,d)
        self.a=self.web("invite",name="North")["agent"]
        self.phase=lambda p:self.pc.bots[self.a].update(phase=p)

    def configure(self,bot):
        self.pc.bots[bot]["phase"]="routine"
        response=self.web("routine",bot=bot,url=origin+"/mock",key="fixture-key")
        self.assertNotIn("fixture-key",str(response))
        self.assertEqual(response["phase"],"verify")
        self.assertEqual(self.web("verify",bot=bot)["phase"],"checking")
        self.pc.bots[bot]["phase"]="ready"

    def test_stages(self):
        self.assertEqual(self.web("state")["phase"],"pairing")
        self.phase("routine")
        with self.assertRaises(cloud.Problem):self.web("verify")
        self.configure(self.a)
        for phase in ["checking","rejected","recovery","ready"]:
            self.phase(phase)
            self.assertEqual(self.web("state")["phase"],phase)
            if phase!="ready":
                with self.assertRaises(cloud.Problem):self.web("send",prompt="Test")
        self.phase("checking")
        self.web("verify")
        self.assertEqual(self.pc.verifies,1)
        self.phase("recovery")
        with self.assertRaises(cloud.Problem):self.web("verify")
        self.assertFalse(self.pc.issues)
        self.assertNotIn("fixture-key","".join(self.db.iterdump()))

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

    def test_no_overwrite(self):
        self.configure(self.a)
        with self.assertRaises(cloud.Problem):self.web("invite",add="1",name="north")
        with self.assertRaises(cloud.Problem):self.web("routine",url=origin+"/mock",key="fixture-key",revision="1",binding=uid())
        self.assertEqual(len(self.pc.bots),1)
        self.assertEqual(self.web("state")["phase"],"ready")

    def test_routine_revision(self):
        self.configure(self.a)
        with self.assertRaises(cloud.Problem):self.web("routine",url=origin+"/mock",key="fixture-key",revision="0")
        self.assertEqual(self.web("routine",url=origin+"/mock",key="fixture-key",revision="1")["revision"],2)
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

