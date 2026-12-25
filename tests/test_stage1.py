"""Run inside the isolated web service or a local Python with IANA tzdata."""
import io
import json
import os
import secrets
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app


class AccountTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env=patch.multiple(app,STATE=Path(tmp.name),ORIGIN="")
        env.start()
        self.addCleanup(env.stop)
        self.password=secrets.token_urlsafe(24)
        app.initialize(self.password)
        self.cookie=""

    def call(self,path,data=None,status=200,**extra):
        body=json.dumps(data).encode() if data is not None else b""
        env=dict(PATH_INFO="/api/"+path,REQUEST_METHOD="POST" if body else "GET",
                 CONTENT_TYPE="application/json",CONTENT_LENGTH=str(len(body)),HTTP_X_COGNIVA="1",
                 HTTP_COOKIE=self.cookie,HTTP_HOST="localhost",HTTP_ORIGIN="http://localhost")
        env["wsgi.input"]=io.BytesIO(body)
        env.update(extra)
        headers={}
        def response(code,pairs):
            self.assertEqual(int(code.split()[0]),status)
            headers.update(pairs)
        result=json.loads(b"".join(app.app(env,response)))
        if "Set-Cookie" in headers:
            self.cookie=headers["Set-Cookie"].split(";")[0]
            self.assertIn("HttpOnly",headers["Set-Cookie"])
        return result

    def login(self,password=None,status=200):
        self.call("login",dict(username="admin",password=password or self.password),status)

    def test_requires_login_and_origin(self):
        self.call("state",status=401)
        self.call("checks",status=401)
        self.call("login",{},403,HTTP_ORIGIN="http://example.invalid")
        self.call("login",{},403,HTTP_X_COGNIVA="")
        self.call("health",status=403,HTTP_HOST="example.invalid")

    def test_does_not_reset(self):
        self.login()
        self.call("zone",{"zone":"Asia/Seoul"})
        self.call("defer",{})
        app.initialize(secrets.token_urlsafe(20))
        self.call("logout",{})
        self.login()
        self.assertEqual(self.call("state")["step"],"check")
        self.assertEqual(self.call("state")["zone"],"Asia/Seoul")
        self.call("back",{})
        self.assertEqual(self.call("state")["step"],"choose")

    def test_expiry_and_logout(self):
        self.login()
        old=self.cookie
        self.call("logout",{})
        self.cookie=old
        self.call("state",status=401)
        self.login()
        with app.connect() as db:
            db.execute("UPDATE sessions SET expires=0")
        self.call("zone",{"zone":"UTC"},401)

    def test_checks_and_order(self):
        self.login()
        self.call("defer",{},409)
        self.call("zone",{"zone":"Invalid/Zone"},400)
        self.call("zone",{"zone":"UTC"})
        self.call("finish",{},409)
        self.call("defer",{})
        with patch.object(app,"probe",return_value=False):
            self.call("finish",{},409)
        self.assertEqual(self.call("state")["step"],"check")
        with patch.object(app,"probe",return_value=True):
            self.assertEqual(self.call("finish",{})["step"],"home")
        self.call("back",{},409)

    def test_change_revokes_other_session(self):
        self.login()
        old=self.cookie
        self.login()
        new=secrets.token_urlsafe(20)
        self.call("password",{"old":self.password,"new":new,"confirm":"bad"},400)
        self.call("password",{"old":"bad","new":new,"confirm":new},400)
        self.call("password",{"old":self.password,"new":new,"confirm":new})
        self.cookie=old
        self.call("state",status=401)
        self.login(self.password,401)
        self.login(new)
        body=(app.STATE/"space.db").read_bytes()
        self.assertNotIn(new.encode(),body)
        self.assertNotIn(self.password.encode(),body)

    def test_retry_window(self):
        for _ in range(6):
            self.login("wrong",401)
        self.login(status=429)

if __name__=="__main__":
    unittest.main(verbosity=2)
