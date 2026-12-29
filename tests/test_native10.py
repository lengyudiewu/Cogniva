"""Offline checks for the native assistant bridge."""
import asyncio
import io
import json
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import engine, hermes_models, portal, studio


class TranscriptPaging(unittest.TestCase):
    def test_large_native_page_preserves_the_last_reply(self):
        from urllib.parse import parse_qs, urlsplit
        sid="cogniva-long"
        pair=[dict(session_id=sid,role="user",content="q"*8100),
              dict(session_id=sid,role="assistant",content="a"*8200,finish_reason="stop")]
        rows=pair*250+[dict(pair[0],content="next"),dict(pair[1],content="done")]
        def read(req,timeout):
            query=parse_qs(urlsplit(req.full_url).query)
            offset,limit=(int(query[k][0]) for k in ("offset","limit"))
            return io.BytesIO(json.dumps(dict(session_id=sid,data=rows[offset:offset+limit])).encode())
        with patch.object(studio,"read",return_value="fixture"),patch.object(studio,"build_opener") as opener:
            opener.return_value.open.side_effect=read
            turns=studio.native_turns("",sid,complete=True)
        self.assertEqual(len(turns),251)
        self.assertEqual(turns[-1][:2],("next","done"))


class NativeBridge(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        studio.dbinit(self.db)
        studio.save(self.db,{"active":True})
        self.cid=self.chat("new")["id"]
        self.sid="cogniva-"+self.cid
        self.gateway=self.enterContext(patch.object(studio,"gateway"))

    def chat(self,action,**data):
        return studio.chats(self.db,action,dict(persona="workbench",id=getattr(self,"cid",""),**data))

    def page(self,q):
        return dict(session_id=self.sid,data=[
            dict(session_id=self.sid,role="user",content=studio.question_with_page(q,"local")),
            dict(session_id=self.sid,role="assistant",content="fixture-42",finish_reason="stop")])

    def test_lost_first_response_read_once_then_offline_search(self):
        self.gateway.side_effect=[TimeoutError(),self.page("ask"),TimeoutError()]
        self.assertEqual(self.chat("say",value="ask",page="local"),{"answer":"fixture-42"})
        self.assertEqual(self.gateway.call_count,2)
        self.assertTrue(self.gateway.call_args.args[0].startswith("/p/workbench/api/sessions/"+self.sid+"/messages?"))
        self.assertEqual(self.chat("read")["messages"],[dict(question="ask",answer="fixture-42")])
        with patch.object(portal,"labels",return_value={}), patch.object(portal.desktop,"device",return_value=None), \
             patch.object(portal.knowledge,"bookmarks",side_effect=OSError()),patch("cabinet.listing",return_value={"items":[]}):
            self.assertEqual(portal.find(self.db,None,dict(q="fixture-42"),{})["chats"],
                             [dict(id=self.cid,title="ask",persona="workbench")])

    def test_compacted_history_can_lose_a_finish_marker_but_new_replies_need_one(self):
        first=self.page("first")
        self.gateway.side_effect=[TimeoutError(),first]
        self.chat("say",value="first",page="local")
        first["data"][1].pop("finish_reason")
        page=dict(first,data=first["data"]+self.page("next")["data"])
        page["data"][-1].pop("finish_reason")
        self.gateway.side_effect=[first,TimeoutError(),page]
        with self.assertRaises(TimeoutError):self.chat("say",value="next",page="local")
        self.gateway.side_effect=None
        self.gateway.return_value=page
        self.assertTrue(self.chat("read")["pending"])
        page["data"][-1]["finish_reason"]="stop"
        page["data"][1]["content"]="different"
        self.assertTrue(self.chat("read")["pending"])
        page["data"][1]["content"]="fixture-42"
        reply=self.chat("read")
        self.assertFalse(reply["pending"])
        self.assertEqual([m["question"] for m in reply["messages"]],["first","next"])

    def test_different_first_turn_is_not_a_receipt(self):
        self.gateway.side_effect=[TimeoutError(),self.page("different")]
        with self.assertRaises(TimeoutError):self.chat("say",value="ask")
        self.assertEqual(self.chat("list")["items"],[])

    def test_pending_repeat_is_not_the_previous_answer(self):
        page=self.page("ask")
        page["data"].append(dict(session_id=self.sid,role="user",content="ask"))
        self.gateway.side_effect=[TimeoutError(),page]
        with self.assertRaises(TimeoutError):self.chat("say",value="ask")
        self.assertEqual(self.chat("list")["items"],[])

    def test_missing_response_header_preserves_sent_id(self):
        self.gateway.side_effect=[({"choices":[{"message":{"content":"ok"}}]},{}),TimeoutError()]
        self.chat("say",value="ask")
        self.assertEqual(self.chat("read")["chat"]["session"],self.sid)

    def test_legacy_first_turn_receipt_survives_schema_upgrade(self):
        import hashlib
        self.db.executescript("""DROP TABLE pending_chat;
            CREATE TABLE pending_chat(chat TEXT PRIMARY KEY, question_hash TEXT NOT NULL);""")
        self.db.execute("INSERT INTO pending_chat VALUES(?,?)",
                        (self.cid,hashlib.sha256(b"ask").hexdigest()))
        studio.dbinit(self.db)
        self.gateway.return_value=self.page("ask")
        self.assertEqual(self.chat("read")["messages"],[dict(question="ask",answer="fixture-42")])
        self.assertFalse(studio.pending_reply(self.db,self.cid))

    def test_imported_transcript_restores_only_on_send_and_keeps_personas_separate(self):
        import migration_local
        for persona in ("personal","workbench"):
            cid="imported-"+persona
            row=dict(id=cid,title="Imported",folder="",pin=0,archived=0,created=1,
                     persona=persona,turn=1,question="Which color?",answer="Indigo",ts=2)
            memory=io.BytesIO()
            with zipfile.ZipFile(memory,"w") as bundle:
                bundle.writestr("workspace/conversations.jsonl",json.dumps(row)+"\n")
            with zipfile.ZipFile(memory) as bundle:
                migration_local.conversations(self.db,bundle,migration_local.Result(True))
            chat=studio.chats(self.db,"read",dict(id=cid,persona=persona))
            self.assertFalse(chat["pending"])
            self.assertEqual(chat["messages"],[dict(question="Which color?",answer="Indigo")])
            self.gateway.assert_not_called()
            args=dict(id=cid,persona=persona,value="Which color again?")
            with patch.object(studio,"restore_turns",side_effect=studio.Issue("api.chat_restore")):
                with self.assertRaisesRegex(studio.Issue,"api.chat_restore"):
                    studio.chats(self.db,"say",args)
            self.gateway.assert_not_called()
            self.assertIsNone(studio.pending_reply(self.db,cid))
            with patch.object(studio,"restore_turns") as restore:
                self.gateway.return_value=({"choices":[{"message":{"content":"Still indigo"}}]}, {})
                studio.chats(self.db,"say",args)
                sid=restore.call_args.args[0]
                self.assertEqual(restore.call_args.args[1:],(persona,[("Which color?","Indigo",2)]))
                path,body,headers,*_=self.gateway.call_args.args
                self.assertEqual(headers["X-Hermes-Session-Id"],sid)
                self.assertEqual(path,("/p/workbench" if persona=="workbench" else "")+"/v1/chat/completions")
                self.assertEqual(body["messages"],[{"role":"user","content":args["value"]}])
                self.gateway.side_effect=[{"session_id":sid,"data":[]},self.gateway.return_value]
                studio.chats(self.db,"say",dict(args,value="Next"))
                restore.assert_called_once()
                self.assertEqual(self.gateway.call_args.args[2]["X-Hermes-Session-Id"],sid)
            self.gateway.side_effect=None
            self.gateway.reset_mock()

    def test_review_route_and_recall_are_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            def store(name,text,folder): (folder/name).write_text(text,encoding="utf8")
            def secret(key):
                return dict(token="example",path="/test") if key=="gateway-hermes" else "fixture-"+key
            self.enterContext(patch.multiple(engine,home=home,owned=lambda p:p,store=store,read=lambda k:True,
                              team_key=lambda k:"fixture",workbench_key=lambda:"fixture"))
            work=home/"profiles"/"workbench"
            team=work.parent/"team"
            for enabled in (True,False):
                cfg=dict(model=dict(id="main"),routes={},recall=["workbench"] if enabled else [])
                if enabled:cfg["routes"]["background_review"]=dict(id="review",ref="secondary",url="https://example.invalid")
                opts=dict(_config_version=61,model={},agent={},timezone="UTC",display={},mcp_servers={})
                env={}
                engine.model_routes(opts,cfg,env,secret)
                engine.configure_profiles(opts,cfg,env,secret)
                profile=json.loads((work/"config.yaml").read_text())
                review=profile["auxiliary"]["background_review"]
                self.assertEqual(review,opts["auxiliary"]["background_review"])
                self.assertTrue(review["enabled"] and profile["skills"]["ledger"] and profile["curator"]["enabled"])
                self.assertNotIn("memory",opts)
                self.assertEqual("memory" in profile,enabled)
                self.assertEqual("fixture-secondary" in (work/".env").read_text(),enabled)
                self.assertIn("OPENVIKING_API_KEY=fixture-ov-workbench",(work/".env").read_text())
                self.assertEqual(profile["mcp_servers"]["openviking"]["tools"]["include"],["find","read"])
                self.assertNotIn("OPENVIKING_API_KEY=",(team/".env").read_text())
                self.assertNotIn("fixture-secondary",(team/".env").read_text())
                if enabled:
                    self.assertEqual(review["model"],"review")
                    self.assertEqual(profile["memory"]["nudge_interval"],0)
                    self.assertEqual(profile["memory"]["openviking"]["user"],"workbench")

    def test_native_static_catalog_and_device_status(self):
        oauth=NS(_build_oauth_catalog=lambda:[dict(id="fixture",flow="device_code")],
                 _start_device_code_flow=AsyncMock(return_value=dict(verification_url="https://example.invalid",user_code="demo",expires_in=10,session_id="sample")),
                 poll_oauth_session=AsyncMock(return_value=dict(status="approved",account_email="private")))
        modules={"hermes_cli.web_routers":NS(oauth=oauth),
                 "hermes_cli.models_catalog_static":NS(OPENROUTER_MODELS=[]),
                 "hermes_cli.models":NS(static_catalog=lambda p:["plugin-model"]),
                 "hermes_cli.provider_catalog":NS(provider_catalog=lambda:[NS(slug="fixture",label="Example")])}
        with patch.dict(sys.modules,modules):
            self.assertEqual(hermes_models.catalog()["fixture"]["models"],["plugin-model"])
            send=Mock()
            self.assertEqual(asyncio.run(hermes_models.device("fixture",send)),{"state":"approved"})
            oauth.poll_oauth_session.assert_awaited_once_with("fixture","sample")
            self.assertEqual(send.call_count,1)
