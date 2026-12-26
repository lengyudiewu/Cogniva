"""Paperclip Dot contract fixture. No network, account or model required."""
import sys,sqlite3,unittest,uuid
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/"ops"),str(root)]
import cloud,studio

agent,issue,binding=[str(uuid.uuid4()) for _ in range(3)]
origin="https://example.invalid"
prefix="companies/test/"
class Board:
    def __init__(self):
        self.invited=False
        self.enabled=False
        self.phase="new"
        self.tasks=[]
        self.comments=[]
        self.posts=[]
    def __call__(self,path,data=None,method=None):
        if data is not None:self.posts.append((path,data))
        if path=="instance/settings/experimental":
            if method=="PATCH":self.enabled=data["enableOpenAiDot"]
            return {"enableOpenAiDot":self.enabled}
        if path==prefix+"dot-invitations":
            if data is not None:self.invited=True
            return {"agent":{"id":agent,"name":"Dots"}} if self.invited else None
        if path.endswith("/dot-binding/event-test"):
            self.phase="checking"
            return {}
        if path==prefix+"agents/"+agent+"/dot-binding":
            if method=="DELETE":
                self.phase="new"
                return {}
            if data is not None:
                self.phase="pairing"
                return dict(instructions="Connect the private Paperclip Dot plugin.",pairingCode="EXAMPLE",expiresAt="2030-01-01T09:30:00Z")
            phase=self.phase
            b=dict(id=binding,status="ready" if phase in ("expired","ready") else phase,
                   connected=phase not in ("new","pairing"),subscriptionExpired=phase=="expired",
                   subscriptionVerified=phase in ("ready","checking","subscribe"),
                   hasPendingChallenge=phase=="checking",wakeVerified=phase=="ready")
            return dict(enabled=True,resourceUrl=origin+"/mcp/runner",canConfigureConnection=True,
                        agentLifecycleState="ready",binding=b if phase!="new" else None)
        if path==prefix+"issues":
            assert not self.tasks and data["assigneeAgentId"]==agent
            self.tasks.append(dict(**data,id=issue,companyId="test",identifier="COG-1",createdByUserId="owner"))
            return self.tasks[0]
        if path.startswith(prefix+"issues?assigneeAgentId="+agent):return self.tasks
        if path=="issues/"+issue:return self.tasks[0]
        if path=="issues/"+issue+"/comments":
            self.tasks[0]["status"]="in_progress"
            self.comments.append(dict(id=str(uuid.uuid4()),body=data["body"],authorUserId="owner"))
            return self.comments[-1]
        if path=="issues/"+issue+"/comments?order=asc":return self.comments
        if path=="issues/"+issue+"/runs?view=recent":return [dict(id=binding,agentId=agent,status="succeeded")]
        if path=="heartbeat-runs/"+binding:return dict(agentId=agent,companyId="test",nativeIssueId=issue,
            resultJson=dict(result=dict(summary="Original summary"),internal="not visible"))
        raise AssertionError(path)
    def reply(self,text):
        self.tasks[0]["status"]="done"
        self.comments.append(dict(id=str(uuid.uuid4()),body=text,authorAgentId=agent))

def setup(db,board):
    db.execute("CREATE TABLE external_members(kind TEXT PRIMARY KEY,agent TEXT,name TEXT)")
    cloud.delivery_schema(db)

class Dots(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.pc=Board()
        setup(self.db,self.pc)
        for p in (patch.object(cloud,"ORIGIN",origin),patch.object(cloud,"management",return_value=(prefix,self.pc)),
                  patch.object(studio,"config",return_value={"notify":"fake"})):
            p.start();self.addCleanup(p.stop)
        self.handle=lambda op,**d:cloud.handle(self.db,op,dict(provider="dot",**d))
        self.assist=lambda op,**d:cloud.for_assistant(self.db,op,d)
        self.assertEqual(self.handle("state")["phase"],"new")
        pair=self.handle("invite")
        self.assertEqual("EXAMPLE",pair["code"])
        self.assertNotIn("prompt",pair)
        self.assertEqual(self.handle("guide")["code"],pair["code"])
        self.assertNotIn("code",self.handle("state"))
        self.assertTrue(self.pc.enabled)
        self.assertNotIn("EXAMPLE",str(self.db.execute("select * from external_members").fetchall()))
        self.pc.phase="ready"
    def test_disconnect(self):
        state=self.handle("state")
        self.assertEqual(state["binding"],binding)
        with self.assertRaises(cloud.Problem):self.handle("disconnect",bot=agent,binding="stale")
        self.assertEqual(self.pc.phase,"ready")
        self.assertTrue(self.handle("disconnect",bot=agent,binding=binding)["ok"])
        self.assertEqual(self.handle("state")["phase"],"new")
        self.assertEqual(self.db.execute("SELECT agent FROM external_members").fetchone()[0],agent)
    def test_subscription(self):
        self.pc.phase="subscribe"
        self.assertEqual(self.handle("event-test")["phase"],"checking")
        with self.assertRaises(cloud.Problem):self.handle("send",prompt="test")
        self.pc.phase="expired"
        self.assertEqual(self.handle("invite")["phase"],"expired")
        self.assertEqual(sum(p.endswith("/dot-binding") for p,_ in self.pc.posts),1)
        self.pc.phase="ready"
        self.assertEqual(self.handle("state")["phase"],"ready")
    def test_conversation(self):
        t=self.handle("send",prompt="Explore")
        self.assertEqual(self.assist("dots_list")["items"][0]["id"],t["id"])
        self.handle("send",id=t["id"],prompt="Update")
        self.assertEqual(self.pc.posts[-1][1],dict(body="Update",reopen=False))
        self.pc.reply("First reply")
        self.pc.phase="expired"
        self.assertEqual(self.handle("read",id=issue)["messages"][-1]["text"],"First reply")
        with self.assertRaises(cloud.Problem):self.handle("send",id=issue,prompt="wait")
        self.pc.phase="ready"
        self.handle("send",id=issue,prompt="Continue")
        self.assertTrue(self.pc.posts[-1][1]["reopen"])
        self.pc.reply("<message>literal</message>")
        self.assertEqual([m["text"] for m in self.assist("dots_read",id=issue)["messages"]],
            ["Explore","Update","First reply","Continue","<message>literal</message>"])
        self.assertEqual(self.db.execute("select count(*) from dot_delivery").fetchone()[0],0)
    def test_scope(self):
        self.handle("send",prompt="test")
        self.pc.tasks[0]["assigneeAgentId"]="other"
        self.assertFalse(self.handle("list")["items"])
        for op in ("send","read"):
            with self.assertRaises(cloud.Problem):self.handle(op,id=issue,prompt="test")
        with self.assertRaises(cloud.Problem):self.assist("invite")
        with self.assertRaises(cloud.Problem):self.handle("read",id="../agents")
    def test_summary(self):
        self.handle("send",prompt="test")
        self.pc.tasks[0]["status"]="done"
        self.assertEqual(self.handle("read",id=issue)["messages"][-1]["text"],"Original summary")
    def test_notify(self):
        with patch.object(studio,"handle") as send,patch.object(studio,"report",return_value={"live":{"fake":"connected"}}) as report:
            self.assist("dots_send",prompt="test")
            cloud.deliver_ready(self.db);send.assert_not_called()
            self.pc.reply("Original 1")
            cloud.deliver_ready(self.db);cloud.deliver_ready(self.db)
            send.assert_called_once_with(self.db,{},"deliver",{"text":"Original 1","_internal_codex":True})
            self.assist("dots_send",id=issue,prompt="next")
            cloud.deliver_ready(self.db)
            self.pc.reply("Original 2")
            report.return_value={"live":{}}
            cloud.deliver_ready(self.db);send.assert_called_once()
            report.return_value={"live":{"fake":"connected"}}
            cloud.deliver_ready(self.db);cloud.deliver_ready(self.db)
            self.assertEqual([a.args[3]["text"] for a in send.call_args_list],["Original 1","Original 2"])


    def test_assistant_route(self):
        import app,locker,io,json
        from contextlib import nullcontext
        def invoke(action,token="local",**data):
            raw=json.dumps(dict(action=action,**data)).encode()
            env=dict(PATH_INFO="/api/desktop/hermes",HTTP_HOST="web:8080",REQUEST_METHOD="POST",
                     HTTP_X_ASSISTANT=token,CONTENT_LENGTH=str(len(raw)))
            env["wsgi.input"]=io.BytesIO(raw)
            codes=[]
            payload=b"".join(app.app(env,lambda status,headers:codes.append(status)))
            return codes[0].split()[0],json.loads(payload)
        with patch.object(app,"connect",side_effect=lambda:nullcontext(self.db)),patch.object(locker,"desktop_key",return_value="local"):
            self.assertEqual(invoke("dots_send","wrong",prompt="test")[0],"403")
            self.assertEqual(invoke("dots_list")[1]["items"],[])
            code,task=invoke("dots_send",prompt="test")
            self.assertEqual(code,"200")
            self.pc.reply("Answer")
            self.assertEqual(invoke("dots_read",id=task["id"])[1]["messages"][-1]["text"],"Answer")
            self.assertNotEqual(invoke("dots_invite")[0],"200")

