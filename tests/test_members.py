"""Local member and Paperclip regression cases. No provider network calls."""
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ops"))
import cloud,desktop

class Members(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        desktop.init(self.db)
        cloud.delivery_schema(self.db)
        self.db.execute("CREATE TABLE external_members(kind TEXT PRIMARY KEY,agent TEXT,name TEXT)")
    def test_revisions_do_not_duplicate_conversations(self):
        rows=[dict(id="same",root="P",name="same",updated=k) for k in [4,3,2,1]]
        rows.append(dict(id="different",root="P",name="same",updated=1))
        s=desktop.public(dict(roots='["P"]',machine="",code="",seen=0,catalog=json.dumps(rows),models="[]"))
        self.assertEqual([t["updated"] for t in s["threads"]],[4,1])
    def test_respect_order_and_multiple_roots(self):
        folders=[dict(name=k,id=k,path=p) for k,p in [('z','Z'),('a','A'),('z','B'),('c','B')]]
        rows=[dict(id=x,root=x,group=g,updated=1) for x,g in [('A','A'),('B','B'),('C',None)]]
        s=desktop.public(dict(roots='["*"]',folders=json.dumps(folders),catalog=json.dumps(rows),machine="",code="",seen=0,models='[]'))
        self.assertEqual(s["projects"],['Z','A'])
        self.assertEqual([t["group"] for t in s["threads"]],['A','Z',None])
    def test_targeted_steer(self):
        secret="a"*64
        f=dict(machine="test",roots=["*"])
        with self.db:
            r=desktop.poll(self.db,dict(f,join=True),secret)
        with self.db:desktop.handle(self.db,"approve",r)
        key=desktop.device(self.db)['fingerprint']
        with self.db:self.db.execute("insert into jobs(device,id,state,thread,root,kind) values(?,'A','working','',':recent','send')",(key,))
        with self.db:
            desktop.poll(self.db,dict(f,accepted="A",live=dict(job="A",root=r"D:\Work",turn="T",thread="C")),secret)
        for mode in ['steer','queue']:
            with self.db:desktop.handle(self.db,'followup',dict(id='A',mode=mode,prompt=mode))
        with self.db:
            out=desktop.poll(self.db,dict(f,accepted="A"),secret)
        self.assertEqual(out["steer"]["prompt"],"steer")
        with self.db:
            desktop.poll(self.db,dict(f,accepted="A",live=dict(job="A",root=r"D:\Work",turn="T",thread="C",ack=dict(id=out["steer"]["id"],ok=True))),secret)
        with self.db:
            out=desktop.poll(self.db,dict(f,accepted="A"),secret)
        self.assertNotIn("steer",out)
    def test_local_member_does_not_fake_invite(self):
        with patch.object(cloud,"ORIGIN",""):
            self.assertEqual(cloud.handle(self.db,"state",dict(provider="dot"))["phase"],"local")
            with self.assertRaises(cloud.Problem):cloud.handle(self.db,"invite",dict(provider="grok"))
    def test_http_pauses_without_erasing_bindings(self):
        import team,studio
        with self.db:
            self.db.execute("insert into external_members values('dot','dot-id','D')")
            self.db.execute("insert into external_members values('grok','grok-id','G')")
            self.db.execute("insert into desktop(slot,machine) values(1,'saved')")
        with patch.object(cloud.public_site,"ENABLED",True), \
             patch.object(cloud.public_site,"origin",return_value="http://192.0.2.7:8880",create=True), \
             patch.object(cloud.public_site,"secure",return_value=False,create=True), \
             patch.object(cloud,"ORIGIN","https://192.0.2.7:8443"),patch.object(cloud,"management") as manage:
            for provider in ("dot","grok"):
                self.assertEqual(cloud.handle(self.db,"state",dict(provider=provider)),{"phase":"local"})
                for op in ("send","invite","verify","routine","event-test","install-dot","disconnect","guide"):
                    with self.assertRaisesRegex(cloud.Problem,"api.paperclip_url"):
                        cloud.handle(self.db,op,dict(provider=provider))
            for action in ("grok_send","dots_send"):
                with self.assertRaises(cloud.Problem):cloud.for_assistant(self.db,action,{})
            manage.assert_not_called()
            with self.assertRaises(desktop.Problem):desktop.poll(self.db,{},None)
            with self.assertRaises(desktop.Problem):desktop.handle(self.db,"send",{},"hermes")
            self.assertIsNone(desktop.handle(self.db,"status",{})["device"])
            self.assertEqual(desktop.device(self.db)["machine"],"saved")
            self.assertEqual(self.db.execute("select count(*) from external_members").fetchone()[0],2)
            agents=[dict(id=a,lifecycleState="ready",status="idle") for a in ("dot-id","grok-id","main")]
            with patch.object(studio,"config",return_value={"active":True}), \
                 patch.object(team,"vault",return_value=dict(agent="main",company="test")), \
                 patch.object(desktop,"pc",return_value=agents):
                self.assertEqual(list(team.members(self.db)),[dict(id="main",name="Hermes")])

    def test_operator_survives_http_and_origin_switch(self):
        import tempfile
        from types import SimpleNamespace
        original="https://192.0.2.7:8443"
        jar=[SimpleNamespace(name="fixture",value="mock",is_expired=lambda:False)]
        with tempfile.TemporaryDirectory() as folder,patch.object(cloud,"SESSION",Path(folder)/"session"), \
             patch.object(cloud.os,"chown",create=True),patch.object(cloud,"ORIGIN",original), \
             patch.object(cloud.public_site,"ENABLED",True), \
             patch.object(cloud.public_site,"origin",return_value="http://192.0.2.7:8880",create=True) as origin:
            cloud.operator_session(jar,"test")
            self.assertEqual(json.loads(cloud.SESSION.read_text())["origin"],original)
            with self.assertRaises(cloud.Problem):cloud.management()
            self.assertEqual(cloud.management(internal=True)[0],"companies/test/")
            import studio
            from io import BytesIO
            with patch.object(studio,"config",return_value=dict(active=True,model="test",rev="r1")), \
                 patch.object(studio,"report",return_value={"online":True}), \
                 patch.object(cloud,"read",return_value={"hermes":"fixture"}), \
                 patch.object(cloud,"build_opener") as opener:
                reply=BytesIO(b'{"adapterType":"hermes_gateway","lifecycleState":"verifying","lifecycleError":"failed","lifecycleHolds":["manual"]}')
                reply.status=200
                request=opener.return_value.open
                request.return_value=reply
                self.assertEqual(cloud.verify_assistant(None,None),"r1")
                request.assert_called_once()
                sent=request.call_args.args[0]
                self.assertEqual((sent.get_method(),sent.full_url),("GET","http://paperclip:3100/api/agents/fixture"))
            for address in (original,"https://example.invalid:8443","https://192.0.2.7"):
                origin.return_value=address
                self.assertTrue(cloud.allowed())
                self.assertEqual(cloud.management()[0],"companies/test/")
                self.assertEqual(cloud.public_origin(),address)

    def test_approved_does_not_mean_ready(self):
        for provider in ('dot','grok'):
            with self.db:self.db.execute("insert into external_members values(?,?,?)",(provider,'00000000-0000-0000-0000-000000000001','Test'))
            for verified in (False,True):
                def call(path):
                    binding=dict(id="binding",providerKind="openai_dot",companyId="test",agentId="00000000-0000-0000-0000-000000000001",
                                 status='ready',connected=True,wakeVerified=verified,subscriptionVerified=True,subscriptionExpired=False)
                    if provider=="grok":
                        binding.update(id="binding",providerKind="grok_bot",companyId="test",agentId="00000000-0000-0000-0000-000000000001",
                            routine=dict(bindingId="binding",configured=True,revision=1,verified=verified))
                    return dict(enabled=True,resourceUrl="https://example.invalid/mcp/runner",agentLifecycleState="ready",binding=binding)
                with patch.object(cloud,"ORIGIN","https://example.invalid"),patch.object(cloud,"management",return_value=('companies/test/',call)):
                    status=cloud.handle(self.db,"state",dict(provider=provider))
                    self.assertEqual(status["phase"]=="ready",verified)
    def test_dot_waits_for_lifecycle_without_resubscribing(self):
        agent="00000000-0000-0000-0000-000000000002"
        self.db.execute("insert into external_members values('dot',?,'Test')",(agent,))
        ready=dict(status="ready",connected=True,wakeVerified=True,subscriptionVerified=True,subscriptionExpired=False,
                   id="binding",agentId=agent,companyId="test",providerKind="openai_dot")
        def state(lifecycle="verifying",**kw):
            def call(path):
                return dict(enabled=True,resourceUrl="https://example.invalid/mcp/runner",
                    agentLifecycleState=lifecycle,binding=dict(ready,**kw))
            with patch.object(cloud,"ORIGIN","https://example.invalid"),patch.object(cloud,"management",return_value=("companies/test/",call)):
                return cloud.handle(self.db,"state",dict(provider="dot"))["phase"]
        self.assertEqual(state(),"checking")
        self.assertEqual(state("ready"),"ready")
        self.assertEqual(state(subscriptionExpired=True),"expired")
        self.assertNotEqual(state("ready",subscriptionExpired=True),"ready")
        self.assertNotIn(state("unknown"),("checking","ready"))
        for key in ("connected","wakeVerified","subscriptionVerified","subscriptionExpired","status"):
            self.assertNotIn(state(**{key:None}),("checking","ready"))

    def test_activity_excludes_direct_chat(self):
        with self.db:self.db.execute("insert into jobs(id,issue) values('j','issue')")
        agents=[dict(id='a',name='Codex'),dict(id='b',name='Grok Bot')]
        issues=[dict(id=issue,createdByAgentId=source,assigneeAgentId=target,title='T',status='done') for issue,source,target in [('issue','a','a'),('1','a','b'),('2','b','b'),('3',None,'a')]]
        with patch.object(desktop,'vault',return_value=dict(company='test')),patch.object(desktop,'pc',side_effect=[issues,agents]):
            rows=cloud.activity(self.db)
        self.assertEqual([(r['source'],r['target']) for r in rows],[('Codex','Grok Bot'),('Grok Bot',None)])
