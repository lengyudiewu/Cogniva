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
import install


class AccountTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env=patch.multiple(app,STATE=Path(tmp.name),ORIGIN="")
        env.start()
        self.addCleanup(env.stop)
        self.password=secrets.token_urlsafe(24)
        app.initialize(secrets.token_urlsafe(24))
        self.cookie=""
        with app.connect() as db:
            app.rotate(db,self.password)

    def test_install_credentials(self):
        with tempfile.TemporaryDirectory() as tmp,patch.multiple(
                install,ROOT=Path(tmp),project="first",origin="https://host.test",create=True
        ),patch.object(install,"run",return_value=""),patch.object(install,"private_dir",side_effect=lambda p:p.mkdir(exist_ok=True)):
            secret,_=install.credentials()
            self.assertGreaterEqual(len(secret),26)
            self.assertEqual(install.credentials()[0],secret)
            with patch.object(install,"project","other"):
                self.assertNotEqual(install.credentials()[0],secret)
            for tty,mode in [(True,"initial"),(False,"initial"),(True,"configured")]:
                out=io.StringIO()
                with patch.object(sys,"stdout",out),patch.object(out,"isatty",return_value=tty),patch.object(install,"dc",return_value=mode):
                    install.login_info()
                self.assertEqual(secret in out.getvalue(),tty and mode=="initial")

    def test_scoped_actions_and_reauthentication(self):
        self.login()
        self.call("plans/list/not-an-action",{},404)
        self.call("cabinet/reveal",{},400)
        self.call("plans/download",{},400)
        self.call("knowledge/sync-device",{"enable":"1"},400)
    def test_first_sign_in(self):
        # Exercise a genuine blank database independently of the configured user.
        with tempfile.TemporaryDirectory() as tmp,patch.object(app,"STATE",Path(tmp)):
            app.initialize(self.password)
            self.login()
            other=self.cookie
            self.login()
            limited=self.cookie
            self.assertEqual(self.call("state"),{"mustChangePassword":True})
            for path in ("zone","finish","members/invite","studio/model","codex/send"):
                self.call(path,{},403)
            self.call("checks",status=403)
            new=secrets.token_urlsafe(24)
            for a,b in (("short","short"),(new,new+"x"),(self.password,self.password)):
                self.call("password",{"new":a,"confirm":b},400)
            self.assertEqual(self.call("state"),{"mustChangePassword":True})
            self.call("password",{"new":new,"confirm":new})
            self.assertNotIn(self.cookie,(limited,other))
            self.assertEqual(self.call("state")["step"],"choose")
            for sid in (limited,other):
                self.cookie=sid
                self.call("state",status=401)
            app.initialize(self.password)
            self.login(self.password,401)
            self.login(new)
            self.assertEqual(self.call("state")["step"],"choose")
            self.call("password",{"new":self.password,"confirm":self.password},400)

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

    def test_session_schema_upgrade(self):
        self.login()
        with app.connect() as db:
            db.execute("ALTER TABLE sessions DROP COLUMN idle_until")
            db.execute("ALTER TABLE owner DROP COLUMN idle_minutes")
            app.session_schema(db)
            app.session_schema(db)
        self.assertEqual(self.call("session")["idle_minutes"],30)

    def test_idle_timeout_tracks_activity_only(self):
        with patch.object(app.time,"time",return_value=100000) as clock:
            self.login()
            self.assertEqual(self.call("session")["remaining"],1800)
            for bad in ["0","7","-1","999999"]:
                self.call("idle",{"minutes":bad},400)
            self.call("idle",{"minutes":"5"})
            clock.return_value+=290
            self.assertEqual(self.call("state")["remaining"],10)
            self.assertEqual(self.call("session")["remaining"],10)
            self.assertEqual(self.call("activity",{})["remaining"],300)
            clock.return_value+=300
            self.call("activity",{},401)
            self.call("state",status=401)
            self.call("session",status=401)
            self.login()
            self.assertEqual(self.call("session")["idle_minutes"],5)
            self.call("idle",{"minutes":"720"})
            clock.return_value+=app.TTL-10
            self.assertEqual(self.call("activity",{})["remaining"],10)
            clock.return_value+=10
            self.call("session",status=401)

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
        self.assertEqual(self.call("state")["step"],"model")
        self.assertEqual(self.call("state")["zone"],"Asia/Seoul")
        self.call("studio/go",{"step":"check"})
        self.call("back",{})
        self.assertEqual(self.call("state")["step"],"model")
        self.call("studio/go",{"step":"choose"})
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

    def test_review_survives_login_and_returns_to_enrollment(self):
        self.login()
        with app.connect() as db:
            db.execute("UPDATE owner SET zone='UTC',step='model'")
        self.call("studio/go",{"step":"verify"},400)
        self.call("studio/go",{"step":"check"})
        self.call("studio/go",{"step":"verify"})
        self.call("logout",{})
        self.login()
        self.assertEqual(self.call("state")["step"],"verify")
        with patch.object(app,"probe",return_value=False):
            self.call("finish",{},409)
        self.assertEqual(self.call("state")["step"],"verify")
        self.call("studio/go",{"step":"check"})
        self.assertEqual(self.call("state")["step"],"check")
        self.call("back",{})
        self.assertEqual(self.call("state")["step"],"model")
        self.call("studio/go",{"step":"check"})
        self.call("studio/go",{"step":"verify"})
        with patch.object(app,"probe",return_value=True):
            self.assertEqual(self.call("finish",{})["step"],"home")
        self.call("studio/go",{"step":"verify"},400)
        self.assertEqual(self.call("state")["step"],"home")

    def test_checks_and_order(self):
        self.login()
        self.call("defer",{},409)
        self.call("zone",{"zone":"Invalid/Zone"},400)
        self.call("zone",{"zone":"UTC"})
        self.call("finish",{},409)
        self.call("defer",{})
        self.assertEqual(self.call("state")["step"],"model")
        self.call("finish",{},409)
        self.call("studio/go",{"step":"channels"},400)
        self.call("studio/go",{"step":"check"})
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
