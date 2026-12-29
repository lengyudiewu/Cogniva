"""Assistant setup regressions. No network or real model credentials."""
from pathlib import Path
import json
import sys
import sqlite3
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio

class SetupTests(unittest.TestCase):
    def setUp(self):
        db=self.db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("CREATE TABLE owner(zone TEXT,step TEXT);INSERT INTO owner VALUES('Asia/Shanghai','model');")
        studio.dbinit(db)
        self.cfg={"active":True,"rev":"abc","profile":{"name":"Example"},"model":{"provider":"Original"}}
        studio.save(db,self.cfg)
        for name in ("read","write","request_model","vault","gateway"):
            m=patch.object(studio,name)
            setattr(self,name,m.start())
            self.addCleanup(m.stop)
        self.call=lambda op,**kw:studio.handle(db,{"step":"model"},op,kw)
        self.read.return_value={"p":{"mode":"key","label":"Example"},"q":{"mode":"device","label":"OAuth"}}

    def test_saved_persona_and_photo_only_changes_keep_the_gateway(self):
        args=dict(name="First",workName="Second")
        self.call("profile",**args)
        rev=studio.config(self.db)["rev"]
        self.write.reset_mock()
        for photo in ("", "data:image/webp;base64,YWJj"):
            self.call("profile",**args,avatar=photo,workAvatar=photo)
            self.assertEqual(studio.config(self.db)["rev"],rev)
        self.write.assert_not_called()
        self.call("profile",**args,workStyle="Revised")
        self.assertNotEqual(studio.config(self.db)["rev"],rev)

    def test_personas_do_not_overwrite_each_others_photo(self):
        photo="data:image/webp;base64,YWJj"
        self.call("profile",name="First",workName="Second",avatar=photo,workAvatar=photo)
        self.call("profile",name="First",workName="Second",avatar="")
        cfg=studio.config(self.db)
        self.assertEqual(cfg["profile"]["avatar"],"")
        self.assertEqual(cfg["workAvatar"],photo)
        self.assertEqual(cfg["workName"],"Second")
        with self.assertRaises(studio.Issue):
            self.call("profile",name="First",workAvatar="data:image/svg+xml,invalid")
        self.call("profile",name="First",workAvatar="")
        self.assertEqual(studio.config(self.db)["workAvatar"],"")

    def test_no_channels_waits_only_for_gateway(self):
        cfg={**self.cfg,"channels":{}}
        self.read.return_value={"rev":"abc","installed":True}
        self.gateway.side_effect=OSError()
        self.assertFalse(studio.passed(cfg))
        self.gateway.side_effect=None
        self.gateway.return_value={"platforms":{}}
        self.assertTrue(studio.passed(cfg))
        self.assertEqual(studio.report(cfg)["live"],{})
        cfg["channels"]={"weixin":"Weixin"}
        self.assertFalse(studio.passed(cfg))

    def test_skip_is_independent(self):
        self.assertTrue(studio.passed({"active":False}))
        self.gateway.assert_not_called()

    def test_switching_generation(self):
        self.read.return_value={"rev":"previous"}
        self.assertEqual(self.call("status")["live"],{})
        self.assertFalse(studio.passed(self.cfg))

    def test_device(self):
        self.request_model.return_value={"state":"pending"}
        self.call("device",provider="q")
        self.request_model.assert_called_once_with("device","q")
        with self.assertRaises(studio.Issue):self.call("device",provider="p")
        self.request_model.return_value={"ok":True}
        self.call("model",provider="q",model="demo")
        self.assertEqual(studio.config(self.db)["model"]["native"],"q")
        self.vault.assert_not_called()

    def test_rejected_key_keeps_original(self):
        self.request_model.return_value={"ok":False}
        with self.assertRaises(studio.Issue):self.call("model",provider="p",model="demo",key="fixture")
        self.assertEqual(studio.config(self.db),self.cfg)
        self.vault.assert_called_with(self.vault.call_args_list[0].args[0],erase=True)

    def test_native_credential_scope(self):
        self.request_model.return_value={"ok":True}
        self.call("model",provider="p",model="demo",key="fake-secret")
        current=studio.config(self.db)
        self.assertNotIn("fake-secret",json.dumps(current))
        self.assertNotIn("fake-secret",str(self.write.call_args))
        self.assertEqual(current["model"]["native"],"p")
        with self.assertRaises(studio.Issue):
            self.call("model",provider="自定义",model="demo",ref=current["model"]["ref"],url="https://example.org")


    def test_assigned_models(self):
        self.request_model.return_value={"ok":True}
        self.call("model",provider="p",model="primary",key="fixture",stay="1")
        main=studio.config(self.db)["model"]
        self.call("model",role="vision",reuse="main")
        self.assertEqual(studio.config(self.db)["routes"]["vision"],main)
        with self.assertRaises(studio.Issue):self.call("model",role="fallback",reuse="main")
        for role in ("vision","title_generation","fallback"):
            self.call("model",provider="q",model="other",role=role)
        self.assertEqual(self.db.execute("SELECT step FROM owner").fetchone()[0],"model")
        cfg=studio.config(self.db)
        self.assertEqual(cfg["model"],main)
        self.assertEqual(cfg["routes"],self.write.call_args.args[1]["routes"])
        with self.assertRaises(studio.Issue):self.call("model",role="fallback",provider="p",model="primary",ref=main["ref"])
        with self.assertRaises(studio.Issue):self.call("model",role="unlisted",provider="q",model="x")
        self.request_model.return_value={"ok":False}
        with self.assertRaises(studio.Issue):self.call("model",provider="q",model="bad",role="vision")
        self.assertEqual(studio.config(self.db),cfg)
        self.call("model",role="vision",reset="1")
        self.assertNotIn("vision",studio.config(self.db)["routes"])

    def test_credential_in_use_by_auxiliary(self):
        self.request_model.return_value={"ok":True}
        self.call("model",role="vision",provider="p",model="image",key="fixture")
        ref=studio.config(self.db)["routes"]["vision"]["ref"]
        with self.assertRaises(studio.Issue):self.call("forget",ref=ref)
        self.call("model",role="vision",reset="1")
        self.call("forget",ref=ref)
        self.vault.assert_called_with(ref,erase=True)

    def test_channel_homes(self):
        self.cfg.update(channels={"weixin":"Weixin","telegram":"Telegram"},notify="weixin")
        self.read.return_value={"rev":"abc","homes":{"telegram":True}}
        studio.save(self.db,self.cfg)
        self.call("home",platform="weixin",enabled="1")
        self.assertEqual(self.write.call_args.args[1]["homes"],{"telegram":True,"weixin":True})
        self.call("home",platform="weixin",enabled="0")
        self.assertEqual(studio.config(self.db)["notify"],"weixin")
        self.call("unlink",platform="weixin")
        self.assertEqual(studio.config(self.db)["homes"],{"telegram":True})
        with self.assertRaises(studio.Issue):self.call("home",platform="weixin",enabled="1")

    def test_native_mapping(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ops"))
        self.addCleanup(sys.path.pop,0)
        import engine
        options={"platforms":{"telegram":{"extra":{"test":True}}}}
        env={"TELEGRAM_ALLOWED_USERS":"12","FEISHU_ALLOWED_USERS":"ou_fixture","WEIXIN_HOME_CHANNEL":"old"}
        self.cfg.update(channels={"telegram":"Telegram","feishu":"Feishu"},homes={"telegram":True,"feishu":True},
                        routes={"vision":{"id":"v","native":"p","ref":"r"},"fallback":{"id":"b","native":"q"}})
        engine.home_channels(options,self.cfg,env)
        engine.model_routes(options,self.cfg,env,lambda ref:"fixture")
        self.assertEqual(env["WEIXIN_HOME_CHANNEL"],"")
        self.assertEqual(env["FEISHU_HOME_CHANNEL"],"ou_fixture")
        self.assertTrue(options["platforms"]["telegram"]["extra"]["test"])
        self.assertEqual(options["platforms"]["telegram"]["home_channel"]["chat_id"],"12")
        self.assertEqual(options["fallback_providers"],[{"provider":"q","model":"b"}])
        self.assertEqual(env[options["auxiliary"]["vision"]["key_env"]],"fixture")
        self.assertNotIn('"fixture"',json.dumps(options))
        for lang in ("zh-CN","en"):
            strings=json.loads((Path(__file__).resolve().parents[1]/"web"/"locales"/(lang+".json")).read_text("utf8"))["messages"]
            self.assertTrue(all("ui.role_"+key in strings for key in studio.roles))
