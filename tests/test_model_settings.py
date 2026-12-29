"""Unified settings use model doubles and a temporary, single-owner database."""
import io
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio
import archive, cabinet, knowledge


class ModelSettings(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("CREATE TABLE owner(zone,step);INSERT INTO owner VALUES('UTC','model');")
        studio.dbinit(self.db)
        self.enterContext(patch.object(studio,"write"))
        self.enterContext(patch.object(studio,"read",return_value={
            "oauth":{"mode":"device","label":"Account"},
            "deepseek":{"mode":"key","label":"Native"}}))
        self.enterContext(patch.object(knowledge,"read",return_value=True))
        self.enterContext(patch.object(studio,"request_model",return_value={"ok":True}))
        self.enterContext(patch.object(archive,"state",return_value={"enabled":False}))
        self.vault=self.enterContext(patch.object(studio,"vault",return_value="fixture"))
        self.probe=self.enterContext(patch.object(studio,"http",return_value={
            "choices":[{"message":{"content":"ok"}}]}))

    def call(self,action="model",**data):
        row=self.db.execute("SELECT * FROM owner").fetchone()
        return studio.handle(self.db,row,action,data)

    def settings(self):
        return knowledge.handle(self.db,"settings",{})

    def enable(self):
        self.call("install",assistant="hermes")
        self.call("profile",name="Assistant")

    def test_skip_new_credential_and_reuse_without_chat(self):
        self.assertEqual(self.settings()["mode"],"off")
        self.assertFalse(self.settings()["model"])
        with self.assertRaises(studio.Issue):
            self.call(role="extract",mode="follow")
        with self.assertRaises(studio.Issue):
            self.call(provider="DeepSeek",model="main",key="fixture")
        result=self.call(role="extract",mode="fixed",provider="DeepSeek",model="solo",key="fixture")
        self.assertFalse(result["profileModels"])
        self.assertNotIn("fixture",json.dumps(result))
        ref=result["assistant"]["knowledge"]["ref"]
        self.assertEqual(self.settings()["modelId"],"solo")
        self.call(role="extract",mode="fixed",provider="DeepSeek",model="solo2",ref=ref)
        self.vault.assert_called_with(ref)
        with self.assertRaises(studio.Issue):
            self.call(role="extract",mode="fixed",provider="OpenAI",model="other",ref=ref)
        self.assertEqual(self.settings()["modelId"],"solo2")
        self.call("go",step="check")
        self.assertEqual(self.db.execute("SELECT step FROM owner").fetchone()[0],"check")
        self.enable()
        self.call(provider="DeepSeek",model="main",ref=ref)
        self.assertEqual(self.settings()["modelId"],"solo2")
        self.assertEqual(len(studio.config(self.db)["refs"]),1)

    def test_follow_fixed_and_native_auto_are_distinct(self):
        self.enable()
        self.call(provider="deepseek",model="first",key="fixture")
        original=studio.config(self.db)["model"]
        self.assertEqual(self.settings()["mode"],"follow")
        self.assertEqual(self.settings()["modelId"],"first")
        self.call(role="title_generation",follow="1")
        self.call(role="workbench",reuse="main")
        self.call(provider="deepseek",model="second",ref=original["ref"])
        cfg=studio.config(self.db)
        self.assertEqual(cfg["routes"]["title_generation"],cfg["model"])
        self.assertEqual(cfg["routes"]["workbench"],original)
        self.assertEqual(self.settings()["modelId"],"second")
        self.call(role="title_generation",reset="1")
        self.call(role="workbench",reset="1")
        self.call(provider="oauth",model="account-only")
        self.assertEqual(studio.config(self.db)["routes"],{})
        self.assertTrue(self.settings()["incompatible"])
        self.assertTrue(self.settings()["paused"])
        self.assertFalse(self.settings()["model"])
        self.call(provider="deepseek",model="third",ref=original["ref"])
        self.assertEqual(self.settings()["modelId"],"third")
        self.call("disable")
        with self.assertRaisesRegex(studio.Issue,"api.assistant_setup"):
            self.call(provider="DeepSeek",model="disabled",key="fixture")
        self.assertFalse(self.settings()["model"])
        self.call("install")
        self.assertEqual(self.settings()["modelId"],"third")

    def test_list_an_existing_services_models_without_copying_the_credential(self):
        self.enable()
        ref=self.call(provider="DeepSeek",model="main",key="fixture")["assistant"]["model"]["ref"]
        self.probe.return_value={"data":[{"id":"main"},{"id":"second"},{"id":"second"},None,
                                        {"id":"illegal name"},{"id":25}]}
        result=self.call("compatible-models",ref=ref,url="https://ignored.invalid")
        self.assertEqual(result,{"models":["main","second"]})
        self.assertEqual(self.probe.call_args.args,(studio.providers["DeepSeek"]+"/models",))
        self.assertEqual(self.probe.call_args.kwargs["headers"],{"Authorization":"Bearer fixture"})
        self.vault.assert_called_with(ref)
        with self.assertRaisesRegex(studio.Issue,"api.credential_missing"):
            self.call("compatible-models",ref="unknown")
        self.probe.return_value={"data":None}
        with self.assertRaisesRegex(studio.Issue,"api.model_list_failed"):
            self.call("compatible-models",ref=ref)
        self.probe.return_value={"choices":[{"message":{"content":"ok"}}]}
        routes=self.call(role="workbench",provider="DeepSeek",ref=ref,model="manually-entered")["assistant"]
        self.assertEqual(routes["routes"]["workbench"]["id"],"manually-entered")
        self.assertEqual(set(routes["refs"]),{ref})

    def test_pin_main_survives_change_and_relay_uses_original_binding(self):
        self.enable()
        self.call(provider="deepseek",model="first",key="fixture")
        self.call(role="extract",mode="fixed",reuse=self.settings()["model"])
        self.call(provider="oauth",model="account-only")
        route=studio.config(self.db)["knowledge"]
        self.assertEqual(self.settings()["modelId"],"first")
        self.assertFalse(self.settings()["incompatible"])
        self.assertFalse(self.settings()["canFollow"])
        with self.assertRaises(studio.Issue):
            self.call("forget",ref=route["ref"])
        body=b'{"messages":[],"model":"ignored"}'
        env={"wsgi.input":io.BytesIO(body),"REQUEST_METHOD":"POST",
             "HTTP_AUTHORIZATION":"Bearer dummy","CONTENT_LENGTH":str(len(body))}
        with patch.object(knowledge,"team_key",return_value="dummy"),\
             patch.object(knowledge,"vault",return_value="fixture") as vault,\
             patch.object(knowledge,"build_opener") as opener:
            response=io.BytesIO(b"{}")
            from email.message import Message
            response.headers=Message()
            opener.return_value.open.return_value=response
            output=knowledge.inference(env,lambda *a:None,lambda:self.db)
            self.assertEqual(b"".join(output),b"{}")
            vault.assert_called_once_with(route["ref"])
            req=opener.return_value.open.call_args.args[0]
            self.assertEqual(json.loads(req.data)["model"],"first")
            self.assertEqual(req.full_url,route["url"]+"/chat/completions")
        self.call(role="extract",mode="off")
        self.call("forget",ref=route["ref"])
        self.call(provider="DeepSeek",model="new",key="fixture")
        self.assertEqual(self.settings()["mode"],"off")
        self.assertFalse(self.settings()["model"])

    def test_existing_route_is_fixed_and_failed_save_preserves_it(self):
        self.enable()
        self.call(provider="OpenAI",model="legacy",key="fixture")
        cfg=studio.config(self.db)
        cfg.pop("knowledgeMode")
        studio.save(self.db,cfg)
        self.db.execute("UPDATE owner SET step='home'")
        self.call(provider="DeepSeek",model="new",key="fixture")
        self.assertEqual(self.settings()["modelId"],"legacy")
        self.probe.side_effect=OSError()
        with self.assertRaises(studio.Issue):
            self.call(role="extract",mode="fixed",provider="OpenAI",model="broken",key="fixture")
        self.assertEqual(self.settings()["modelId"],"legacy")
        self.call(role="extract",mode="follow")
        self.assertEqual(self.settings()["modelId"],"new")
        self.assertEqual(self.db.execute("SELECT step FROM owner").fetchone()[0],"home")

    def test_grants_and_embeddings(self):
        self.db.execute("CREATE TABLE embedding_routes(binding)")
        item=dict(cabinet="sample",provider="cabinet",id="embed",url="https://fixture.invalid")
        self.db.execute("INSERT INTO embedding_routes VALUES(?)",(json.dumps(item),))
        choices={"kv-sample":item}
        with patch.object(cabinet,"available_models",side_effect=lambda *_:choices.copy()):
            with self.assertRaises(studio.Issue):
                self.call(role="extract",mode="fixed",reuse="kv-sample")
            choices["kv-sample"]=dict(item,id="chat")
            with patch.object(cabinet,"model_binding",return_value=(choices["kv-sample"],"fixture")):
                self.call(role="extract",mode="fixed",reuse="kv-sample")
                self.probe.assert_called_once()
            self.assertEqual(self.settings()["modelId"],"chat")
            choices.clear()
            self.assertTrue(self.settings()["paused"])
            self.assertFalse(self.settings()["model"])
        self.vault.assert_not_called()
