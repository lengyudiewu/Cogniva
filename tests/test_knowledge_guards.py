"""Regression coverage for native knowledge scopes, learning and report projections."""
import io
import json
from pathlib import Path
import sys
import tempfile
import sqlite3
import unittest
from unittest.mock import patch,Mock
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import autolearn, cabinet, knowledge, studio, synthesis, viking


class Guards(unittest.TestCase):
    def setUp(self):
        tmp=self.enterContext(tempfile.TemporaryDirectory())
        path=Path(tmp)/"settings.db"
        self.db=sqlite3.connect(path)
        self.other=sqlite3.connect(path,timeout=.2)
        self.addCleanup(self.db.close)
        self.addCleanup(self.other.close)
        studio.dbinit(self.db)
        knowledge.bookmarks(self.db)
        self.enterContext(patch.object(knowledge,"read",return_value=True))
        self.enterContext(patch.object(cabinet,"Store",side_effect=AssertionError("not a fixture")))
        self.route=dict(cabinet="lab",id="chat",url="https://wrong.invalid",provider="old")
        self.cfg=dict(knowledge=self.route,knowledgeMode="fixed",autoLearning="epoch",
                      learningSince=1000,learning=list(viking.AGENTS))
        studio.save(self.db,self.cfg)
        self.db.commit()

    def test_excluded_cannot_recall_or_submit(self):
        for text in ("这段话请勿写入长期记忆，用过就忘","本轮仅供临时使用","不要把这些内容保存在记忆里",
                     "do not add this to memory","仅本轮有效","请勿记录","这次用完就忘","这份报价只能用于本次分析","这份报价只用这一次，别存"):
            with self.subTest(text=text),patch.object(knowledge,"Client") as client, \
                    patch.object(knowledge,"route_active",return_value=True) as route:
                self.assertEqual(autolearn.recall(self.cfg,"personal",text),"")
                autolearn.submit(self.db,autolearn.ticket(self.cfg),"owner","document","A","A",text)
                client.assert_not_called()
                route.assert_not_called()
        for text in ("记住下次按净重算","分析长期记忆的设计","临时文件的名称"):
            self.assertFalse(autolearn.excluded(text))

    def test_disabled_learning_survives_slow_model_save(self):
        def choose(db,cfg,data):
            with self.other:
                autolearn.toggle(self.other,dict(enable="0"))
                knowledge.handle(self.other,"document-search",dict(mode="literal"))
            cfg.setdefault("refs",{})["new"]=dict(url="https://new.invalid")
            return dict(ref="new",id="fresh",url="https://new.invalid")
        with patch.object(studio,"model",side_effect=choose),patch("archive.state",return_value={"enabled":False}):
            knowledge.configure_extraction(self.db,studio.config(self.db),dict(mode="fixed"))
        cfg=studio.config(self.db)
        self.assertFalse(cfg["autoLearning"])
        self.assertNotIn("learningSince",cfg)
        self.assertEqual(cfg["learning"],[])
        self.assertEqual(cfg["documentSearch"],"literal")
        self.assertEqual(cfg["knowledge"]["ref"],"new")
        self.assertIn("new",cfg["refs"])

    def test_toggle_does_not_resurrect_changed_route(self):
        def check(db):
            with self.other:studio.save(self.other,dict(knowledge=None,autoLearning=""))
            return dict(model="kv-lab",ready=True)
        with patch.object(knowledge,"settings",side_effect=check),self.assertRaises(studio.Issue):
            autolearn.toggle(self.db,dict(enable="1"))
        self.assertFalse(studio.config(self.db)["knowledge"])

    def test_rename_preserves_use_without_accepting_changed_destination(self):
        renamed=dict(self.route,provider="new",version=3)
        with patch.object(cabinet,"available_models",return_value={"kv-lab":renamed}),              patch.object(cabinet,"model_binding",return_value=(renamed,"fake")):
            state=knowledge.settings(self.db)
            self.assertEqual(state["model"],"kv-lab")
            self.assertEqual(state["extraction"]["provider"],"new")
            self.assertTrue(knowledge.route_active(self.db,self.cfg,self.route))
            self.assertFalse(knowledge.route_active(self.db,self.cfg,dict(self.route,id="replacement")))
            self.assertEqual(autolearn.ticket(self.cfg),autolearn.ticket(dict(self.cfg,knowledge=renamed)))

    def test_owner_experiences_without_receipts_and_own_lineage_only(self):
        root="viking://user/owner/memories/"
        uri=root+"experiences/tip.md"
        other="viking://user/dot/memories/experiences/tip.md"
        client=Mock()
        client.return_value=dict(memories=[dict(uri=uri),dict(uri=other),
            dict(uri=root+"experiences/hidden.md",access="denied"),dict(uri=root+"preferences/file.md")])
        rows=knowledge.listing(self.db,client,"owner",dict(shelf="memory",query="tip"))
        self.assertEqual([uri],[i["uri"] for i in rows["items"]])
        self.assertFalse(knowledge.allowed("dot",uri))
        self.assertFalse(knowledge.allowed("owner",root+"preferences/file.md"))
        client.read.return_value="fiction"
        with patch.object(knowledge,"Client",return_value=client):
            self.assertEqual(autolearn.experience(self.db,dict(role="owner",uri=uri))["messages"][0]["text"],"fiction")
            with self.assertRaises(studio.Issue):autolearn.experience(self.db,dict(role="owner",uri=other))
        src=root+"trajectories/first.md"
        client.side_effect=[dict(items=[dict(uri=src),dict(uri=other)],has_more=False),dict(outcome_distribution={})]
        self.assertEqual([src],[r["uri"] for r in knowledge.lineage(client,"owner",uri,{})["items"]])

    def test_partial_and_denied_hits_are_never_reported_as_full(self):
        ok=viking.LIBRARY+"/ok.md"
        denied=viking.LIBRARY+"/revoked.md"
        responses=dict(resources=[dict(uri=ok,level=2),dict(uri=denied,level=2,access="denied")])
        for failure,expected in [(TimeoutError(),[ok]),(HTTPError("",403,"",{},None),[]),
                                 (dict(files=[denied]),[ok])]:
            client=Mock(side_effect=[responses,failure])
            page=knowledge.listing(self.db,client,"owner",dict(shelf="library",query="search"))
            self.assertEqual(expected,[r["uri"] for r in page["items"]])
            if isinstance(failure,Exception):self.assertTrue(page["partial"])

    def test_report_artifact_is_distinct_from_latest_failed_run_and_migration(self):
        client=Mock(user="dot")
        uri="viking://user/dot/sessions/test"
        def native(path,**kw):
            name=kw.get("compile_name")
            target="viking://user/dot/resources/reports/"+name
            client.ls.return_value=dict(result=[dict(uri=target+"/old.md",isDir=False,modTime="old")])
            if path=="compile/configs":
                return dict(configs=[dict(compile_name=name,skill=synthesis.EXAMPLES+"ov-session-report",
                                         to=target,**{"from":[uri]})] if runs else [])
            return dict(runs=runs)
        client.side_effect=native
        client.read.return_value="old text"
        for runs in ([dict(task_id="new",status="failed",created_at=777)],[]):
            reply=synthesis.session_report(client,uri)
            self.assertEqual(reply["status"],"failed" if runs else "notStarted")
            self.assertEqual(reply["artifactTime"],"old")
            self.assertEqual(reply["content"],"old text")

    def test_drift_isolated_and_export_does_not_need_capabilities(self):
        rows=[dict(synthesis.job_spec(k),update_schedule={"frequency":"daily"}) for k in synthesis.JOBS]
        rows[0]["to"]="viking://resources/unrelated"
        def native(path,**kw):
            if path=="compile/configs":return dict(configs=rows)
            if path=="compile/runs":return dict(runs=[])
            raise AssertionError(path)
        out=synthesis.status(native)
        self.assertTrue(out["jobs"]["briefing"]["drift"])
        self.assertFalse(out["jobs"]["wiki"].get("drift"))
        self.assertEqual(len(synthesis.schedules(native,skip_drift=True)),3)
        with self.assertRaises(studio.Issue):synthesis.submit(native,dict(job="briefing",auto="1"),True)

    def test_relay_rechecks_after_reading_request_body(self):
        payload=json.dumps(dict(messages=[])).encode()
        def change(n):
            with self.other:studio.save(self.other,dict(knowledge=dict(self.route,id="new")))
            return payload
        env=dict(REQUEST_METHOD="POST",HTTP_AUTHORIZATION="Bearer fixture",CONTENT_LENGTH=str(len(payload)))
        env["wsgi.input"]=Mock(read=change)
        start=Mock()
        with patch.object(knowledge,"team_key",return_value="fixture"),              patch.object(knowledge,"build_opener") as opener,              patch.object(cabinet,"model_binding",return_value=(self.route,"synthetic")):
            knowledge.inference(env,start,lambda:self.db)
            opener.assert_not_called()
            self.assertTrue(start.call_args.args[0].startswith("503"))

    def test_recent_reports_failures_and_manual_source_does_not_authorize_peer(self):
        sid="cv-auto-"+"0"*32
        autolearn.record(self.db,"owner","outcome","example",dict(session=sid,status="pending",task="unknown"))
        with patch.object(knowledge,"Client",side_effect=TimeoutError()):
            result=autolearn.recent(self.db)
            self.assertTrue(result["partial"])
            self.assertEqual(result["items"][0]["state"],"unconfirmed")
            with self.assertRaises(studio.Issue):
                autolearn.experience(self.db,dict(role="dot",uri="viking://user/dot/memories/experiences/example.md"))

    def test_renaming_only_allows_same_inference_target_and_grant(self):
        payload=json.dumps(dict(messages=[],model="from-client")).encode()
        env=dict(REQUEST_METHOD="POST",HTTP_AUTHORIZATION="Bearer fixture",CONTENT_LENGTH=str(len(payload)))
        for binding,allowed in [(dict(self.route,provider="renamed",version=2),True),
                                (dict(self.route,url="https://elsewhere.invalid"),False)]:
            env["wsgi.input"]=io.BytesIO(payload)
            start=Mock()
            with patch.object(knowledge,"team_key",return_value="fixture"),                  patch.object(knowledge,"build_opener") as opener,                  patch.object(cabinet,"model_binding",return_value=(binding,"synthetic")):
                knowledge.inference(env,start,lambda:self.db)
                self.assertEqual(opener.called,allowed)
                if allowed:
                    req=opener.return_value.open.call_args.args[0]
                    self.assertEqual(req.full_url,self.route["url"]+"/chat/completions")
                    self.assertEqual(json.loads(req.data)["model"],self.route["id"])

    def test_briefing_state_bound_to_content_and_target(self):
        import delivery
        client=Mock()
        uri=viking.COMPILED+"/briefing/today.md"
        client.raw.return_value=dict(result="text")
        client.return_value=dict(uri=uri)
        with patch.object(delivery,"address",return_value="test:one") as destination:
            first=knowledge.detail(self.db,client,"owner",uri)
            self.assertEqual(first["delivery"],"")
            delivery.enqueue(self.db,"briefing-"+first["deliveryTag"],"test:one","text")
            self.assertEqual(knowledge.detail(self.db,client,"owner",uri)["delivery"],"waiting")
            destination.return_value="test:two"
            self.assertEqual(knowledge.detail(self.db,client,"owner",uri)["delivery"],"")

    def test_create_or_edit_confirmed_but_read_failed(self):
        for editing in (False,True):
            uri=viking.LIBRARY+"/demo.md"
            client=Mock()
            client.write.return_value=dict(uri=uri)
            old=dict(editable=True,title="demo",version="3")
            form=dict(kind="knowledge",text="example",title="demo",version="3")
            if editing:form["uri"]=uri
            failures=[old,TimeoutError()] if editing else [TimeoutError()]
            with patch.object(knowledge,"Client",return_value=client),                  patch.object(knowledge,"create_document") as create,                  patch.object(knowledge,"check_document"),                  patch.object(knowledge,"detail",side_effect=failures),                  patch.object(autolearn,"submit") as submit:
                result=knowledge.handle(self.db,"save",form)
                self.assertEqual(result,dict(uri=uri,role="owner",readPending=True))
                self.assertEqual(create.call_count,int(not editing))
                self.assertEqual(client.write.call_count,int(editing))
                submit.assert_called_once()
        with patch.object(knowledge,"Client",return_value=client),              patch.object(knowledge,"create_document",side_effect=TimeoutError()),              patch.object(autolearn,"submit") as submit:
            with self.assertRaises(TimeoutError):
                knowledge.handle(self.db,"save",dict(kind="knowledge",text="example",title="demo"))
            submit.assert_not_called()

    def test_web_import_carries_checked_generation_for_verify_and_append(self):
        import archive
        def accept(sid,start,items,generation=None):
            if generation!="old":raise studio.Issue("api.archive_inactive")
            if items is None:return dict(offset=3)
            if isinstance(items,dict):return dict(offset=3,verified=3)
            return dict(offset=4,written=True)
        def send(**kw):return knowledge.handle(self.db,"import",dict(id="fiction",**kw))
        with patch.object(knowledge,"settings",return_value=dict(model="saved")),              patch.object(archive,"active_generation",return_value="old") as active,              patch.object(archive,"accept",side_effect=accept) as native:
            self.assertEqual(send(),dict(offset=3,generation="old"))
            verify=dict(items=json.dumps(dict(verify=["abc"])),offset="0")
            append=dict(items=json.dumps(["next"]),offset="3")
            self.assertEqual(send(generation="old",**verify)["verified"],3)
            self.assertTrue(send(generation="old",**append)["written"])
            active.return_value="new"
            native.reset_mock()
            for form in (verify,append):
                with self.assertRaisesRegex(studio.Issue,"archive_changed"):send(**form)
                with self.assertRaisesRegex(studio.Issue,"archive_changed"):send(generation="old",**form)
            native.assert_not_called()

    def test_extraction_conflict_cleans_only_new_reference(self):
        cfg=studio.config(self.db)
        cfg.update(refs={"existing":dict(url=studio.providers["OpenAI"])},active=True)
        studio.save(self.db,cfg)
        self.db.commit()
        for reuse in ("","existing"):
            cfg=studio.config(self.db)
            cfg["active"]=True
            def disable(*args):
                with self.other:studio.save(self.other,dict(cfg,active=False))
            with self.db:studio.save(self.db,cfg)
            with patch.object(studio,"verify_compatible",side_effect=disable),                  patch.object(studio,"vault",return_value="fixture") as vault,                  self.assertRaises(studio.Issue),self.db:
                knowledge.configure_extraction(self.db,studio.config(self.db),
                    dict(mode="fixed",provider="OpenAI",model="new",key="fixture",ref=reuse))
            if reuse:vault.assert_called_once_with("existing")
            else:
                self.assertEqual(vault.call_count,2)
                self.assertEqual(vault.call_args_list[0].args[0],vault.call_args.args[0])
                self.assertTrue(vault.call_args.kwargs.get("erase"))

    def test_recall_stops_and_discards_hints_when_disabled_during_lookup(self):
        events=[]
        def native(path,*args,**kw):
            events.append(path)
            if path=="search/find":
                return dict(memories=[dict(uri="viking://user/personal/memories/experiences/"+name+".md")
                                      for name in ("one","two")])
            with self.other:autolearn.toggle(self.other,dict(enable="0"))
            return "previous hint"
        with patch.object(knowledge,"Client",return_value=native):
            result=autolearn.recall(studio.config(self.db),"personal","sample",db=self.db)
        self.assertEqual(result,"")
        self.assertEqual(events,["search/find","content/read"])
