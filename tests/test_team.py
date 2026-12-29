"""Regression checks for the boundary between native assignments and local conversations."""
import hashlib, io, json, secrets, sqlite3, sys, time, unittest, uuid
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/"ops")]
import desktop, team, cloud

class Collaboration(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        desktop.init(self.db)
        cloud.delivery_schema(self.db)
        self.enterContext(patch.object(cloud,"read",return_value=dict(company="lab",codex="codex",hermes="hermes")))
        self.key=secrets.token_hex(32)
        self.fp=hashlib.sha256(self.key.encode()).hexdigest()
        self.db.execute("insert into desktop(slot,fingerprint,roots,seen) values(1,?,'[\"*\"]',?)",(self.fp,time.time()))
        self.db.commit()

    def test_reject_unverified_caller(self):
        status=[]
        env={"PATH_INFO":"/internal/team/hermes","REQUEST_METHOD":"POST","CONTENT_LENGTH":"2","wsgi.input":io.BytesIO(b"{}")}
        with patch.object(team,"team_key",return_value=secrets.token_hex(32)):
            team.upstream(env,lambda s,h:status.append(s),None)
        self.assertEqual(status,["403 Forbidden"])

    def test_cannot_finish_another_run_or_read_unrelated_work(self):
        actor=dict(company="lab",agent="hermes")
        foreign=dict(companyId="lab",assigneeAgentId="hermes",createdByAgentId="another",checkoutRunId=str(uuid.uuid4()))
        issue=str(uuid.uuid4())
        with patch.object(team,"vault",return_value=actor),patch.object(desktop,"pc",return_value=foreign) as pc:
            with self.assertRaises(ValueError):
                team.execute(self.db,"hermes","finish",dict(issue=issue,run=str(uuid.uuid4()),answer="no"))
            with self.assertRaises(ValueError):team.execute(self.db,"hermes","result",dict(issue=issue))
            self.assertEqual(pc.call_count,2)
            self.assertTrue(all(len(c.args)==2 for c in pc.call_args_list))

    def test_delegation_accepts_only_the_active_team_parent(self):
        actor=dict(company="lab",agent="codex")
        uid,run=str(uuid.uuid4()),str(uuid.uuid4())
        request=dict(member="hermes",task="Check a detail",parent="current")
        current=dict(id=uid,companyId="lab",assigneeAgentId="codex",createdByAgentId="hermes",
                     status="in_progress",checkoutRunId=run)
        def delegate(**kw):
            return team.execute(self.db,"codex","delegate",{**request,**kw})
        with patch.object(team,"vault",return_value=actor),patch.object(team,"members",return_value=[dict(id="hermes")]), \
             patch.object(desktop,"pc",return_value=current) as pc:
            self.db.execute("insert into jobs(id,origin,state,issue,run) values('x','web','working',?,?)",(uid,run))
            with self.assertRaises(ValueError):delegate()
            self.db.execute("update jobs set origin='team'")
            with self.assertRaises(ValueError):delegate(parent=str(uuid.uuid4()))
            with self.assertRaises(ValueError):delegate(arbitrary="a")
            pc.assert_not_called()
            for patch_fields in [dict(companyId="other"),dict(assigneeAgentId="b"),
                                 dict(checkoutRunId="newer"),dict(status="done"),dict(hiddenAt="old")]:
                pc.return_value={**current,**patch_fields}
                with self.assertRaises(ValueError):delegate()
            self.assertTrue(all(len(c.args)==2 for c in pc.call_args_list))
            response=dict(id=str(uuid.uuid4()),identifier="N",companyId="lab",createdByAgentId="codex",
                          assigneeAgentId="hermes",parentId=uid,description="Check a detail",title="Check a detail",status="todo")
            pc.side_effect=[current,response]
            self.assertEqual(delegate()["issue"],response["id"])
            self.assertEqual(pc.call_args.args[3],run)
            self.assertEqual(pc.call_args.kwargs["method"],"POST")
            self.assertEqual(pc.call_args.args[2]["parentId"],uid)
            self.assertTrue(pc.call_args.args[2]["idempotencyKey"])
            for bad in (dict(parentId=None),dict(createdByAgentId="wrong"),dict(assigneeAgentId="other"),
                        dict(deduplicated=True),dict(companyId="other"),dict(description="other")):
                pc.side_effect=[current,dict(response,**bad,id=str(uuid.uuid4()))]
                with self.assertRaises((cloud.Problem,ValueError)):delegate()

    def test_result_reads_known_child_after_parent_finishes(self):
        actor=dict(company="lab",agent="codex")
        parent,run,child=(str(uuid.uuid4()) for _ in range(3))
        args=dict(member="hermes",task="Check a detail",parent="current")
        root=dict(id=parent,companyId="lab",assigneeAgentId="codex",createdByAgentId="hermes",
                  status="in_progress",checkoutRunId=run)
        issue=dict(id=child,identifier="LAB-1",companyId="lab",createdByAgentId="codex",assigneeAgentId="hermes",
                   parentId=parent,description=args["task"],title=args["task"],status="todo")
        self.db.execute("INSERT INTO jobs(id,origin,state,issue,run) VALUES('parent','team','working',?,?)",
                        (parent,run))
        with patch.object(team,"vault",return_value=actor), \
                patch.object(team,"members",return_value=[dict(id="hermes")]), \
                patch.object(desktop,"pc",side_effect=[root,issue]) as pc:
            self.assertEqual(team.execute(self.db,"codex","delegate",args)["issue"],child)
            self.db.execute("UPDATE jobs SET state='done' WHERE id='parent'")
            pc.reset_mock()
            pc.side_effect=[dict(issue,status="in_progress"),[dict(authorAgentId="hermes",body="Checked")]]
            self.assertEqual(team.execute(self.db,"codex","result",dict(issue=child)),
                             dict(status="in_progress",replies=["Checked"]))
            self.assertEqual([call.args for call in pc.call_args_list],
                             [(actor,"issues/"+child),(actor,"issues/"+child+"/comments?order=asc")])

    def test_finish_checks_identity_before_and_after(self):
        key,run=str(uuid.uuid4()),str(uuid.uuid4())
        source=dict(id=key,companyId="lab",assigneeAgentId="hermes",checkoutRunId=run,status="in_progress")
        with patch.object(team,"vault",return_value=dict(agent="hermes",company="lab")):
            for changed in (dict(id="other"),dict(companyId="other"),dict(assigneeAgentId="peer"),dict(status="cancelled")):
                run=source["checkoutRunId"]=str(uuid.uuid4())
                final={**source,"status":"done",**changed}
                with patch.object(desktop,"pc",side_effect=[source,final]),self.assertRaises(ValueError):
                    team.execute(self.db,"hermes","finish",dict(issue=key,run=run,answer="Done"))

    def test_gateway_blocks_heartbeat_from_old_endpoint(self):
        self.db.execute("update desktop set team='yes',endpoint='https://old.invalid'")
        self.db.execute("insert into jobs(id,device,origin,kind,state) values('job',?,'team','send','working')",(self.fp,))
        status=[]
        with patch.multiple(desktop.public_site,ENABLED=True,origin=lambda:"https://new.invalid"),patch.object(team,"team_key",return_value="fixture"):
            team.desktop_gateway({"HTTP_AUTHORIZATION":"Bearer fixture","REQUEST_METHOD":"GET"},
                lambda code,h:status.append(code),lambda:self.db)
        self.assertEqual(status,["401 Unauthorized"])

    def test_old_client_cannot_take_unattended_work(self):
        run,uid=str(uuid.uuid4()),str(uuid.uuid4())
        beat=dict(companyId="lab",agentId="codex",contextSnapshot={"issueId":uid})
        issue=dict(companyId="lab",assigneeAgentId="codex",createdByAgentId="peer",checkoutRunId=run,
                   title="Review",status="in_progress")
        with patch.object(desktop,"vault",return_value=dict(company="lab",agent="codex")), \
             patch.object(team,"members",return_value=[dict(id="peer")]), \
             patch.object(desktop,"pc",side_effect=[beat,issue,{}]) as pc:
            desktop.wake(self.db,run)
            self.assertEqual(pc.call_args.args[2]["status"],"blocked")
            self.assertFalse(self.db.execute("select 1 from jobs").fetchone())

    def test_native_history_supersedes_only_matching_web_text(self):
        self.db.execute("""INSERT INTO jobs(id,device,thread,kind,origin,prompt,answer,turn,issue,state)
          VALUES ('a',?,'t','send','web','prompt','answer','1','issue','done')""",(self.fp,))
        for n,answer in enumerate(("other","answer")):
            self.db.execute("""INSERT INTO jobs(id,device,thread,kind,origin,state)
                VALUES (?,?,'t','history','web','working')""",(str(n),self.fp))
            self.db.commit()
            body=json.dumps([dict(turn="1",question="prompt",answer=answer)])
            with self.db:
                desktop.poll(self.db,dict(roots=["*"],result=dict(id=str(n),text=body,state="done")),self.key)
            row=self.db.execute("SELECT prompt,answer FROM jobs WHERE id='a'").fetchone()
            self.assertEqual(tuple(row),("prompt","answer") if not n else ("",None))
