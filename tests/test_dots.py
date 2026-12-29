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
            b=dict(id=binding,agentId=agent,companyId="test",providerKind="openai_dot",status="ready" if phase in ("expired","ready") else phase,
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
            self.comments.append(dict(id=str(uuid.uuid4()),issueId=issue,companyId="test",body=data["body"],authorUserId="owner"))
            return self.comments[-1]
        if path=="issues/"+issue+"/comments?order=asc":return self.comments
        if path=="issues/"+issue+"/runs?view=recent":
            if self.comments:return []
            return [dict(id=binding,agentId=agent,status="succeeded")]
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
    def test_stale_form_reuses_outstanding_guide(self):
        self.pc.phase="pairing"
        self.pc.posts.clear()
        self.assertTrue(self.handle("invite",binding="")["hasGuide"])
        with self.assertRaises(cloud.Problem):self.handle("guide",bot="other")
        self.assertEqual(self.pc.posts,[])

    def test_stale_subscription_cannot_test_another_binding(self):
        self.pc.phase="subscribe"
        self.pc.posts.clear()
        for args in ({},{"bot":"other","binding":binding},{"bot":agent,"binding":"old"}):
            with self.assertRaises(cloud.Problem):self.handle("event-test",**args)
        self.assertEqual(self.pc.posts,[])

    def test_subscription(self):
        self.pc.phase="subscribe"
        self.assertEqual(self.handle("event-test",bot=agent,binding=binding)["phase"],"checking")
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
        self.assertEqual(self.pc.posts[-1][1]["body"],"Update")
        self.assertFalse(self.pc.posts[-1][1]["reopen"])
        self.assertTrue(uuid.UUID(self.pc.posts[-1][1]["clientRequestId"]))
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
    def test_owner_chat_organization(self):
        self.handle("send",prompt="Explore")
        target=dict(bot=agent,binding=binding)
        layout=lambda op,**d:self.handle("chat-"+op,**target,**d)
        posts=len(self.pc.posts)
        layout("folder",folder="Research")
        layout("folder",folder=" Research ")
        with self.assertRaises(cloud.Problem):layout("move",id=issue,folder="Unknown")
        layout("move",id=issue,folder="Research")
        self.assertEqual(self.handle("list")["folders"],["Research"])
        self.assertEqual(self.handle("list")["items"][0]["folder"],"Research")
        with self.assertRaisesRegex(cloud.Problem,"api.connection_changed"):
            self.handle("chat-archive",id=issue,enabled="1",bot=agent,binding="stale")
        layout("archive",id=issue,enabled="1")
        self.assertGreater(self.handle("list")["items"][0]["archived"],0)
        self.assertEqual(self.handle("read",id=issue)["id"],issue)
        with self.assertRaisesRegex(cloud.Problem,"api.restore"):
            self.handle("send",id=issue,prompt="Archived")
        layout("archive",id=issue,enabled="0")
        item=self.handle("list")["items"][0]
        self.assertEqual((item["folder"],item["archived"]),("Research",0))
        self.assertEqual(len(self.pc.posts),posts)
        self.pc.tasks[0]["assigneeAgentId"]="other"
        with self.assertRaises(cloud.Problem):layout("move",id=issue,folder="")
    def test_chat_organization_tracks_agent_not_oauth_binding(self):
        self.handle("send",prompt="Explore")
        self.handle("chat-folder",folder="Research",bot=agent,binding=binding)
        self.handle("chat-move",id=issue,folder="Research",bot=agent,binding=binding)
        self.handle("chat-archive",id=issue,enabled="1",bot=agent,binding=binding)
        self.handle("disconnect",bot=agent,binding=binding)
        self.handle("invite")
        self.pc.phase="ready"
        old_binding=binding
        replacement=str(uuid.uuid4())
        with patch(__name__+".binding",replacement):
            self.assertEqual(self.handle("state")["binding"],replacement)
            before=self.handle("list")
            self.assertEqual(before["folders"],["Research"])
            item=before["items"][0]
            self.assertEqual(item["folder"],"Research")
            self.assertGreater(item["archived"],0)
            self.assertEqual(self.handle("read",id=issue)["archived"],item["archived"])
            with self.assertRaisesRegex(cloud.Problem,"api.connection_changed"):
                self.handle("chat-archive",id=issue,enabled="0",bot=agent,binding=old_binding)
            self.handle("chat-archive",id=issue,enabled="0",bot=agent,binding=replacement)
            self.assertEqual(self.handle("list")["items"][0]["archived"],0)
        other=str(uuid.uuid4())
        self.db.execute("UPDATE external_members SET agent=? WHERE kind='dot'",(other,))
        with patch(__name__+".agent",other):
            self.assertEqual(self.handle("list")["folders"],[])
            self.assertEqual(self.handle("list")["items"],[])
            self.pc.tasks.append(dict(id=str(uuid.uuid4()),companyId="test",assigneeAgentId=other,
                                      createdByUserId="owner",title="Other Agent",status="done"))
            with patch.object(cloud,"read",return_value=dict(owner="owner",company="test")):
                other_item,=self.handle("list")["items"]
                self.assertEqual((other_item["folder"],other_item["archived"]),("",0))
    def test_summary(self):
        self.handle("send",prompt="test")
        self.pc.tasks[0]["status"]="done"
        self.assertEqual(self.handle("read",id=issue)["messages"][-1]["text"],"Original summary")
    def test_schedule_and_portal_use_paperclip_result(self):
        import portal,team
        self.handle("send",prompt="test")
        self.pc.tasks[0].update(status="done",createdByAgentId="hermes")
        actor=dict(agent="hermes",company="test")
        with patch.object(cloud.desktop,"pc",side_effect=lambda c,path:self.pc(path.replace(
                 "/comments?order=desc&limit=50","/comments?order=asc"))),patch.object(team,"vault",return_value=actor):
            out=portal.details(actor,dict(id=issue))
            self.assertEqual([r["body"] for r in out["messages"]],["Original summary"])
            # Changing the native creator cannot turn a personal task into a delegation.
            with self.assertRaises(ValueError):team.execute(self.db,"hermes","result",dict(issue=issue))
            self.pc.reply("Original comment")
            out=portal.details(actor,dict(id=issue))
            self.assertEqual([r["body"] for r in out["messages"]],["Original comment"])
    def test_summary_excludes_stale_or_foreign_result(self):
        self.handle("send",prompt="test")
        item=self.pc.tasks[0]
        item.update(status="done")
        self.assertIsNone(cloud.run_reply(self.pc,item,"2030-01-01T00:00:00Z"))
        def wrong(path):
            result=self.pc(path)
            if path.startswith("heartbeat-runs/"):result.update(nativeIssueId=str(uuid.uuid4()))
            return result
        self.assertIsNone(cloud.run_reply(wrong,item,""))
    def test_notify(self):
        with patch.object(studio,"handle") as send,patch.object(studio,"report",return_value={"live":{"fake":"connected"}}) as report:
            self.assist("dots_send",prompt="test")
            cloud.deliver_ready(self.db);send.assert_not_called()
            self.pc.reply("Original 1")
            cloud.deliver_ready(self.db);cloud.deliver_ready(self.db)
            send.assert_called_once_with(self.db,{},"deliver",{"text":"Original 1","_internal_codex":True,"_route":"fake"})
            self.assist("dots_send",id=issue,prompt="next")
            cloud.deliver_ready(self.db)
            self.pc.reply("Original 2")
            report.return_value={"live":{}}
            cloud.deliver_ready(self.db);send.assert_called_once()
            report.return_value={"live":{"fake":"connected"}}
            cloud.deliver_ready(self.db);cloud.deliver_ready(self.db)
            self.assertEqual([a.args[3]["text"] for a in send.call_args_list],["Original 1","Original 2"])


    def test_reviews_wait_and_blockers_keep_the_final_delivery(self):
        with patch.object(studio,"handle") as send,patch.object(studio,"report",return_value={"live":{"fake":"connected"}}):
            self.assist("dots_send",prompt="Check the report")
            self.pc.reply("This draft is not final.")
            self.pc.tasks[0]["status"]="in_review"
            cloud.deliver_ready(self.db)
            send.assert_not_called()
            self.pc.reply("Which period?")
            self.pc.tasks[0]["status"]="blocked"
            cloud.deliver_ready(self.db)
            cloud.deliver_ready(self.db)
            self.pc.tasks[0]["status"]="in_progress"
            cloud.deliver_ready(self.db)
            self.pc.reply("Final article")
            cloud.deliver_ready(self.db)
            cloud.deliver_ready(self.db)
            self.assertEqual([a.args[3]["text"] for a in send.call_args_list],["Which period?","Final article"])
            self.assertEqual(self.db.execute("SELECT count(*) FROM dot_delivery").fetchone()[0],0)
            self.assist("dots_send",id=issue,prompt="Further work")
            self.pc.reply("Cancelled draft")
            self.pc.tasks[0]["status"]="cancelled"
            cloud.deliver_ready(self.db)
            self.assertEqual(send.call_count,2)
            self.assertEqual(self.db.execute("SELECT count(*) FROM dot_delivery").fetchone()[0],0)

    def test_resolution_without_a_new_answer_is_not_sent_twice(self):
        with patch.object(studio,"handle") as send,patch.object(studio,"report",return_value={"live":{"fake":"connected"}}):
            self.assist("dots_send",prompt="Check")
            self.pc.reply("Already resolved")
            self.pc.tasks[0]["status"]="blocked"
            cloud.deliver_ready(self.db)
            self.pc.tasks[0]["status"]="done"
            cloud.deliver_ready(self.db)
            self.assertEqual(send.call_count,1)
            self.assertEqual(self.db.execute("SELECT count(*) FROM dot_delivery").fetchone()[0],0)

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

