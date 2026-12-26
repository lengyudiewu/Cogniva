"""Isolated regression checks. No network, accounts or real vault needed."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio

class StudioTests(unittest.TestCase):
    def test_workbench_recent_draft(self):
        personal=self.call("chat-new")["id"]
        work=self.call("chat-new",persona="workbench")["id"]
        self.call("chat-draft",id=personal,value="personal")
        self.call("chat-draft",id=work,value="workspace"*10)
        def recent():
            return self.call("chat-list",persona="workbench")["items"]
        self.assertEqual(len(recent()),1)
        self.assertEqual(recent()[0]["preview"],("workspace"*10)[:48])
        self.assertEqual(self.call("chat-list")["items"][0]["preview"],"")
        self.assertEqual(self.call("chat-read",id=work,persona="workbench")["chat"]["draft"],"workspace"*10)
        self.call("chat-archive",id=work)
        self.assertEqual(recent()[0]["preview"],"")

    def test_profile_isolation_and_legacy_chat(self):
        personal=self.call("chat-new")["id"]
        self.db.execute("DELETE FROM chat_options WHERE chat=?",(personal,))
        work=self.call("chat-new",persona="workbench")["id"]
        self.assertEqual([v["id"] for v in self.call("chat-list")["items"]],[personal])
        self.assertEqual([v["id"] for v in self.call("chat-list",persona="workbench")["items"]],[work])
        with self.assertRaises(studio.Issue):
            self.call("chat-read",id=personal,persona="workbench")
        cfg={"active":True,"model":{"id":"a","ref":"one"},"routes":{"workbench":{"id":"a","ref":"two"}}}
        self.gateway.return_value=({"choices":[{"message":{"content":"ok"}}]}, {})
        with patch.object(studio,"config",return_value=cfg):
            first,second=studio.chat_routes(cfg)
            self.assertNotEqual(first,second)
            for cid,prefix,key in [(personal,"",first),(work,"/p/workbench",second)]:
                self.call("chat-say",id=cid,value="question")
                path,body=self.gateway.call_args.args[:2]
                self.assertEqual((path,body["model"]),(prefix+"/v1/chat/completions",key))
            self.call("chat-choice",id=work,model=first)
            self.call("chat-say",id=work,value="follow up")
            self.assertEqual(self.gateway.call_args.args[1]["model"],first)
            self.assertEqual(self.call("chat-read",id=personal)["choice"],{})

    def test_per_message_options(self):
        cfg={"model":{"id":"a"}}
        with patch.object(studio,"chat_options",return_value={"a":{"efforts":["none","low"]},"b":{"tiers":["priority"]}}):
            route={}
            studio.apply_options(cfg,route,{"effort":"low"})
            self.assertEqual(route,{"model_options":{"reasoning":{"enabled":True,"effort":"low"}}})
            with self.assertRaises(studio.Issue):
                studio.apply_options(cfg,{},{"speed":"priority"})
            with self.assertRaises(studio.Issue):
                studio.apply_options(cfg,{},{"model":"b","effort":"low"})
            studio.apply_options(cfg,route,{"model":"b","speed":"priority"})
            self.assertEqual(route,{"model_options":{"service_tier":"priority"}})
            self.assertEqual(cfg,{"model":{"id":"a"}})

    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("CREATE TABLE owner(zone TEXT, step TEXT); INSERT INTO owner VALUES ('Asia/Shanghai','home');")
        studio.dbinit(self.db)
        for name in ("write","vault","http","gateway"):
            item=patch.object(studio,name)
            setattr(self,name,item.start())
            self.addCleanup(item.stop)
        self.call=lambda op,**data:studio.handle(self.db,dict(zone="Asia/Shanghai",step="home"),op,data)

    def test_model_override_is_scoped_to_chat_request(self):
        self.gateway.return_value=({"choices":[{"message":{"content":"ok"}}]}, {})
        cfg={"model":{"native":"vendor","id":"default"}}
        with patch.object(studio,"config",return_value=cfg), patch.object(studio,"read",return_value={"vendor":{"models":["default","another"]}}):
            cid=self.call("chat-new")["id"]
            with self.assertRaises(studio.Issue):
                self.call("chat-say",id=cid,value="question",model="wrong")
            self.gateway.assert_not_called()
            self.call("chat-say",id=cid,value="question",model="another")
            payload=self.gateway.call_args.args[1]
            self.assertEqual((payload["provider"],payload["model"]),("vendor","another"))
            self.call("chat-say",id=cid,value="next")
            self.assertEqual(self.gateway.call_args.args[1]["model"],"hermes")
            self.assertEqual(cfg["model"]["id"],"default")

    def test_invalid_model_preserves_working_config(self):
        self.call("profile",name="Test")
        initial=studio.config(self.db)
        self.http.return_value={"choices":[]}
        with self.assertRaises(studio.Issue):
            self.call("model",provider="DeepSeek",model="none",key="fake")
        self.assertEqual(studio.config(self.db),initial)
        self.vault.assert_not_called()

    def test_key_does_not_follow_endpoint(self):
        self.call("profile",name="Test")
        self.http.return_value={"choices":[{"message":{"content":"OK"}}]}
        self.call("model",provider="DeepSeek",model="lab",key="only-a-fixture")
        cfg=studio.config(self.db)
        self.assertNotIn("only-a-fixture",json.dumps(cfg))
        self.assertNotIn("only-a-fixture",str(self.write.call_args))
        self.assertEqual(self.write.call_args.args[1]["zone"],"Asia/Shanghai")
        ref=cfg["model"]["ref"]
        with self.assertRaises(studio.Issue):
            self.call("model",provider="自定义",url="https://example.org",model="x",ref=ref)
        with self.assertRaises(studio.Issue):
            self.call("forget",ref=ref)
        self.assertEqual(self.http.call_count,1)

    def test_native_title_never_replaces_a_rename_or_loses_a_reply(self):
        result=({"choices":[{"message":{"content":"ok"}}]},{"X-Hermes-Session-Id":"test-1"})
        for response,title in [({"session":{"title":"Native title"}},"Native title"),(TimeoutError(),"question")]:
            self.gateway.side_effect=[result,response,result]
            cid=self.call("chat-new")["id"]
            self.call("chat-say",id=cid,value="question")
            self.assertEqual(self.call("chat-read",id=cid)["chat"]["title"],title)
            self.call("chat-rename",id=cid,value="Custom")
            self.call("chat-say",id=cid,value="second")
            self.assertEqual(self.call("chat-read",id=cid)["chat"]["title"],"Custom")

    def test_channel_must_be_connected(self):
        cfg={"active":True,"channels":{"weixin":"WeChat"},"model":{"id":"demo"}}
        with patch.object(studio,"config",return_value=cfg),patch.object(studio,"report") as report:
            report.return_value={"online":True,"live":{"weixin":"connecting"}}
            with self.assertRaisesRegex(studio.Issue,"api.channel_offline"):self.call("go",step="check")
            report.return_value["live"]["weixin"]="connected"
            self.call("go",step="check")
            cfg["channels"].clear()
            self.call("go",step="check")

    def test_feishu_binding_and_unlink(self):
        self.http.return_value={"tenant_access_token":"fixture"}
        self.call("bind",platform="feishu",app="demo",user="ou_user",token="only-a-fixture")
        self.assertNotIn("only-a-fixture",json.dumps(studio.config(self.db)))
        self.assertTrue(self.http.call_args.args[0].startswith("https://open.feishu.cn/"))
        self.call("notify",platform="feishu")
        self.call("unlink",platform="feishu")
        self.vault.assert_called_with("feishu",erase=True)
        self.assertEqual(studio.config(self.db)["notify"],"")
        with self.assertRaises(studio.Issue):
            self.call("deliver",text="demo")

    def test_archive_keeps_group_and_draft(self):
        self.call("chat-folder",name="研究")
        cid=self.call("chat-new")["id"]
        self.call("chat-move",id=cid,value="研究")
        self.call("chat-draft",id=cid,value="草稿")
        self.call("chat-archive",id=cid)
        with self.assertRaises(studio.Issue):
            self.call("chat-move",id=cid,value="")
        self.call("chat-archive",id=cid)
        obj=self.call("chat-read",id=cid)["chat"]
        self.assertEqual((obj["draft"],obj["folder"]),("草稿","研究"))

    def test_page_context_is_transient(self):
        self.gateway.return_value=({"choices":[{"message":{"content":"OK"}}]}, {})
        cid=self.call("chat-new")["id"]
        self.call("chat-say",id=cid,value="怎么用",page="Agent · 本地 Codex")
        self.assertIn("Agent · 本地 Codex",self.gateway.call_args.args[1]["messages"][0]["content"])
        self.assertEqual(self.call("chat-read",id=cid)["messages"][0]["question"],"怎么用")

    def test_followup_uses_same_hermes_session(self):
        self.gateway.return_value=({"choices":[{"message":{"content":"OK"}}]},{"X-Hermes-Session-Id":"fixture"})
        cid=self.call("chat-new")["id"]
        for q in ("你好","再见"):
            self.call("chat-say",id=cid,value=q)
        self.assertEqual(self.gateway.call_args.args[2]["X-Hermes-Session-Id"],"fixture")
        self.call("chat-delete",id=cid)
        self.gateway.assert_called_with("/api/sessions/fixture",method="DELETE")
        self.assertEqual(self.call("chat-list")["items"],[])

if __name__=="__main__":
    unittest.main(verbosity=2)
