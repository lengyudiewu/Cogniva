"""Locale files must be complete for shipped languages. Additional packs can fall back."""
import json
from contextlib import nullcontext
from io import BytesIO
import re
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/"ops"),str(root)]
import app
import i18n

class LanguageTests(unittest.TestCase):
    def test_keys(self):
        z,en=(i18n.packs()[k]["messages"] for k in ("zh-CN","en"))
        self.assertEqual(set(z),set(en))
        for k in z:
            self.assertEqual(set(re.findall(r"{\w+}",z[k])),set(re.findall(r"{\w+}",en[k])),k)
            self.assertNotRegex(en[k],"[一-龥]",k)
        paths=list((root/"web").glob("*.js"))+[root/s for s in ["app.py","studio.py","ops/desktop.py","ops/cloud.py"]]
        for p in paths:
            for key in re.findall(r"""['"]((?:api|format|guide|ui)\.[a-z0-9_]+)['"]""",p.read_text("utf8")):
                self.assertIn(key,z,p.name)
    def test_per_request(self):
        for tag,text in (("en-US","Incorrect username"),("zh-CN","账号或密码")):
            lang=i18n.language({"HTTP_ACCEPT_LANGUAGE":tag})
            self.assertIn(text,json.loads(i18n.failure(lang,"api.login_invalid"))["error"])
            self.assertIn("403",i18n.text(lang,"api.verify_http",{"status":403}))
    def test_extra_package(self):
        with patch.object(i18n,"packs",return_value={**i18n.packs(),"fr":{"name":"Français","messages":{"ui.home":"Accueil"}}}):
            lang=i18n.language({"HTTP_ACCEPT_LANGUAGE":"fr-FR"})
            self.assertEqual(i18n.text(lang,"ui.home"),"Accueil")
            self.assertEqual(i18n.text(lang,"ui.settings"),"Settings")
    def test_status_not_messages(self):
        res={"stage":"正在启动助手","message":"正在启动助手"}
        i18n.present("en","/api/studio/status",res)
        self.assertEqual(res,{"stage":"Starting the assistant","message":"正在启动助手"})
        data={"tasks":[{"state":"done","answer":"已停止"},{"state":"stopped","answer":"已停止"}]}
        i18n.present("en","/api/codex/status",data)
        self.assertEqual([t["answer"] for t in data["tasks"]],["已停止","Stopped"])

    def test_workbench_read_failure_does_not_blame_channel_credentials(self):
        with patch.object(app.public_site,"ENABLED",False),patch.object(app,"ORIGIN","https://workspace.invalid"), \
             patch.object(app,"connect",return_value=nullcontext(None)),patch.object(app,"current",return_value={"started":1}), \
             patch.object(app.studio,"handle",side_effect=TimeoutError):
            for lang in ("en","zh-CN"):
                for action,code in (("chat-read","api.service"),("bind","api.channel_failed")):
                    with self.subTest(lang=lang,action=action):
                        raw=b'{"id":"fixture"}'
                        env=dict(REQUEST_METHOD="POST",PATH_INFO="/api/studio/"+action,HTTP_HOST="workspace.invalid",
                                 HTTP_X_COGNIVA_PROTOCOL="https",HTTP_X_COGNIVA="1",CONTENT_TYPE="application/json",
                                 CONTENT_LENGTH=str(len(raw)),HTTP_ACCEPT_LANGUAGE=lang)
                        env["wsgi.input"]=BytesIO(raw)
                        statuses=[]
                        result=json.loads(b"".join(app.app(env,lambda status,headers:statuses.append(status))))
                        self.assertEqual(statuses,["503 Service Unavailable"])
                        self.assertEqual(result["code"],code)
                        self.assertEqual(result["error"],i18n.text(lang,code))


