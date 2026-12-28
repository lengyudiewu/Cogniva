"""Isolated WSGI requests with a temporary owner DB and synthetic ingress and worker."""
from contextlib import redirect_stdout
from http.client import HTTPConnection
import io
import runpy
import threading
from wsgiref.simple_server import make_server
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app
import public_site as site

IP="1.1.1.1"
DOMAIN="desk.example"
BASE="https://"+IP+":8443"
PLAIN="http://"+IP+":8880"
DESK="https://"+DOMAIN+":8443"


class Access(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(app,STATE=root,ORIGIN=BASE))
        self.enterContext(patch.multiple(site,ROOT=root,ENABLED=True,BASE=IP,ORIGIN=BASE,API=root/"api.sock"))
        self.enterContext(patch.dict(os.environ,COGNIVA_HTTP_PORT="8880",COGNIVA_HTTPS_PORT="8443"))
        self.enterContext(patch.object(site,"resolve",return_value={IP}))
        self.verify=self.enterContext(patch.object(site,"verify",return_value="a"*64))
        self.worker=self.enterContext(patch.object(site,"exchange",side_effect=self.exchange))
        self.enterContext(patch.object(app,"encode",side_effect=lambda password,salt:salt+password.encode()))
        app.initialize("first-password")
        with app.connect() as db:
            db.execute("UPDATE owner SET started=1,zone='UTC',step='check'")

    def exchange(self,name,action,**data):
        self.assertTrue(site.authorized(name))
        if action in ("auto","import"):
            site.verify(name)
            site.publish(name)
        if action=="export":return dict(files={"pem":"fixture"})
        return dict(manual=action=="import",expires=42)

    def request(self,url,path="session",form=None,cookie="",expected=200,**extra):
        proto,host=url.split("://")
        raw=json.dumps(form).encode() if form is not None else b""
        env=dict(PATH_INFO="/api/"+path,REQUEST_METHOD="POST" if form is not None else "GET",
                 HTTP_HOST=host,HTTP_ORIGIN=url,HTTP_X_COGNIVA_PROTOCOL=proto,HTTP_COOKIE=cookie,
                 HTTP_X_COGNIVA="1",CONTENT_TYPE="application/json",CONTENT_LENGTH=str(len(raw)))
        env["wsgi.input"]=io.BytesIO(raw)
        env.update(extra)
        headers={}
        def start(status,values):
            self.assertEqual(int(status.split()[0]),expected,(url,path,status))
            headers.update(values)
        body=b"".join(app.app(env,start))
        self.assertEqual(headers["Cache-Control"],"no-store")
        if expected==303:self.assertEqual(env["wsgi.input"].tell(),0)
        return json.loads(body) if body else {},headers

    def test_member_access_tracks_active_protocol(self):
        def allowed():
            statuses=[]
            env=dict(HTTP_HOST="web:8080",PATH_INFO="/internal/member-access",REQUEST_METHOD="GET")
            self.assertEqual(b"".join(app.app(env,lambda status,h:statuses.append(status))),b"")
            return statuses[0]
        self.assertEqual(allowed(),"204 No Content")
        site.publish(IP,"http")
        self.assertEqual(allowed(),"403 Forbidden")
        site.publish(DOMAIN)
        self.assertEqual(allowed(),"204 No Content")

    def login(self,url):
        _,headers=self.request(url,"login",dict(username="admin",password="first-password"))
        value=headers["Set-Cookie"]
        self.assertEqual("; Secure" in value,url.startswith("https://"))
        self.assertIn("HttpOnly; SameSite=Strict",value)
        return value.split(";")[0]

    def test_fallback_login_and_upgrade_downgrade_invalidate_all_sessions(self):
        self.assertEqual(site.initial_http(),PLAIN)
        one=self.login(PLAIN)
        two=self.login(PLAIN)
        self.request(PLAIN,cookie=one)
        self.request(PLAIN,"site",dict(domain="",https="1",mode="auto"),expected=401)
        result,headers=self.request(PLAIN,"site",dict(domain="",https="1",mode="auto"),one)
        self.assertEqual(result["origin"],BASE)
        self.assertIn("Max-Age=0",headers["Set-Cookie"])
        self.assertEqual(site.initial_http(),BASE)
        self.assertEqual((site.ROOT/"domain").read_text(),BASE)
        self.request(BASE,cookie=two,expected=401)
        secure=self.login(BASE)
        self.assertNotEqual(one.split("=")[0],secure.split("=")[0])
        self.request(BASE,cookie=secure.split("=")[0]+"="+one.split("=")[1],expected=401)
        self.request(BASE,"site",dict(domain=IP,https="0"),secure)
        for old in (one,two,secure):
            self.request(PLAIN,cookie=old,expected=401)
        fresh=self.login(PLAIN)
        self.request(PLAIN,cookie=secure+"; "+fresh)
        self.request(PLAIN,"site",dict(domain=IP,https="1",mode="keep"),fresh)
        self.request(BASE,cookie=secure,expected=401)

    def test_domain_switch_and_ip_alias_origin_and_port(self):
        site.initial_http()
        plain="http://"+DOMAIN+":8880"
        result,_=self.request(PLAIN,"site",dict(domain=DOMAIN,https="0"),self.login(PLAIN))
        self.assertEqual(result,dict(address=IP,domain=DOMAIN,origin=plain,ipOrigin=PLAIN,https=False,
                                     httpPort=8880,httpsPort=8443))
        self.worker.assert_not_called()
        self.verify.assert_not_called()
        cookie=self.login(plain)
        self.request(PLAIN,cookie=cookie,expected=401)
        self.request(plain,cookie=cookie,HTTP_ORIGIN=PLAIN,expected=403)
        self.request(plain,"site",dict(domain=DOMAIN,https="1",mode="auto"),cookie)
        self.assertEqual(site.origin(),DESK)
        self.assertEqual(app.ORIGIN,BASE)
        self.assertEqual(site.status()["ipOrigin"],BASE)
        self.request(BASE,cookie=self.login(BASE))
        self.request(DESK,cookie=self.login(DESK))
        for wrong in ("https://"+DOMAIN,"https://"+IP+":8880","https://"+DOMAIN+":8444",
                      "http://other.test:8880","http://"+IP+"@other.test:8880","http://web:8080"):
            self.request(wrong,expected=403)
        for source in (PLAIN,plain):
            _,headers=self.request(source,"login",dict(password="unused"),expected=303,
                                   QUERY_STRING="token=unused",HTTP_X_FORWARDED_PROTO="https")
            self.assertEqual(headers["Location"],DESK+"/")
        self.request(DESK,HTTP_X_COGNIVA_PROTOCOL="http,https",expected=403)
        self.request(DESK,HTTP_ORIGIN="https://"+DOMAIN,expected=403)
        self.request(DESK,"site",dict(domain="",https="1",mode="auto"),self.login(DESK))
        self.assertEqual(site.origin(),BASE)
        self.request(DESK,expected=403)

    def test_initialization_and_remote_device_restrictions(self):
        site.initial_http()
        cookie=self.login(PLAIN)
        for path in ("desktop/tools","desktop/poll","desktop/archive","codex/approve","codex/send"):
            self.request(PLAIN,path,{},cookie,403)
        self.request(PLAIN,"codex/status",{},cookie)
        with patch.object(app.desktop,"device",return_value={"last":0}),patch.object(app.desktop,"recent",return_value=False), \
                patch.object(app,"checks",return_value={"web":False}) as checks,patch.object(app.studio,"passed",return_value=True):
            self.request(PLAIN,"finish",{},cookie,409)
            checks.return_value={"web":True}
            self.assertEqual(self.request(PLAIN,"finish",{},cookie)[0]["step"],"home")
            self.request(PLAIN,"site",dict(domain=IP,https="1",mode="auto"),cookie)
            with app.connect() as db:db.execute("UPDATE owner SET step='check'")
            self.request(BASE,"finish",{},self.login(BASE),409)

    def test_import_export_and_failure_preserve_address(self):
        site.initial_http()
        cookie=self.login(PLAIN)
        self.request(PLAIN,"site/export",dict(domain=IP),cookie,400)
        for invalid in (dict(domain="2.2.2.2",https="0"),dict(domain=IP,https="false")):
            self.request(PLAIN,"site",invalid,cookie,400)
        self.verify.side_effect=OSError
        self.request(PLAIN,"site",dict(domain=DOMAIN,mode="auto"),cookie,400)
        self.assertEqual(site.origin(),PLAIN)
        self.verify.side_effect=None
        result,_=self.request(PLAIN,"site",dict(domain="",mode="import",files='["fixture"]'),cookie)
        self.assertTrue(result["certificate"]["manual"])
        self.worker.assert_called_with(IP,"import",files=["fixture"],password="")
        other=self.login(BASE)
        self.request(BASE,"site/export",dict(domain=DOMAIN),other,400)
        for name in ("",IP):
            self.assertIn("pem",self.request(BASE,"site/export",dict(domain=name),other)[0]["files"])
        self.request(BASE,"site",dict(domain=IP,mode="auto"),other)
        self.request(BASE,cookie=other)

    def test_confirmed_default_cannot_be_replaced_by_initial_fallback(self):
        self.assertFalse((site.ROOT/"domain").exists())
        site.apply(IP,dict(mode="keep"))
        self.assertEqual((site.ROOT/"domain").read_text(),BASE)
        self.assertEqual(site.initial_http(),BASE)

    def test_commands_and_port_changes(self):
        def command(action):
            result=io.StringIO()
            with patch.dict(os.environ,PUBLIC_ORIGIN=BASE,COGNIVA_SITE="1"), \
                    patch.object(sys,"argv",[site.__file__,action]),redirect_stdout(result), \
                    patch("pathlib.Path",side_effect=lambda name:site.ROOT if name=="/site" else Path(name)):
                runpy.run_path(site.__file__,run_name="__main__")
            return result.getvalue().strip()
        self.assertEqual(command("origin"),BASE)
        self.assertEqual(command("initial-http"),PLAIN)
        self.assertEqual(command("origin"),PLAIN)
        old=self.login(PLAIN)
        with patch.dict(os.environ,COGNIVA_HTTP_PORT="80",COGNIVA_HTTPS_PORT="443"):
            public="http://"+IP
            self.assertEqual(command("origin"),public)
            self.request(PLAIN,expected=403)
            self.request(public,cookie=old,expected=401)
            current=self.login(public)
            self.request(public,"site",dict(domain=DOMAIN,https="1",mode="auto"),current)
            self.assertEqual(command("initial-http"),"https://"+DOMAIN)
            self.assertEqual(self.request(public,expected=303)[1]["Location"],"https://"+DOMAIN+"/")
        self.assertEqual(command("origin"),DESK)

    def test_loopback_http_client_and_redirect(self):
        site.initial_http()
        with patch("socket.getfqdn",return_value="localhost"):
            server=self.enterContext(make_server("127.0.0.1",0,app.app))
        thread=threading.Thread(target=server.serve_forever,args=(0.05,),daemon=True)
        thread.start()
        self.addCleanup(thread.join,2)
        self.addCleanup(server.shutdown)
        def post(path,form,cookie=""):
            client=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            try:
                client.request("POST","/api/"+path,json.dumps(form),{
                    "Host":IP+":8880","Origin":PLAIN,"Cookie":cookie,"Content-Type":"application/json",
                    "X-Cogniva":"1","X-Cogniva-Protocol":"http","X-Forwarded-Proto":"https"})
                response=client.getresponse()
                response.read()
                return response
            finally:client.close()
        login=post("login",dict(username="admin",password="first-password"))
        self.assertEqual(login.status,200)
        sid=login.getheader("Set-Cookie").split(";")[0]
        self.assertEqual(post("site",dict(domain=DOMAIN,https="1",mode="auto"),sid).status,200)
        stale=post("login",dict(username="admin",password="first-password"))
        self.assertEqual(stale.status,303)
        self.assertIsNone(stale.getheader("Set-Cookie"))
        self.assertEqual(stale.getheader("Location"),DESK+"/")

    def test_health_legacy_and_local(self):
        site.initial_http()
        self.assertEqual(app.entry(dict(PATH_INFO="/api/health"),IP+":8443"),(BASE,None))
        self.assertEqual(self.request(BASE,expected=303)[1]["Location"],PLAIN+"/")
        (site.ROOT/"domain").write_text(DOMAIN)
        self.assertEqual(site.origin(),DESK)
        self.assertEqual(site.active(),DOMAIN)
        self.assertTrue(site.secure())
        site.apply(DOMAIN,dict(mode="keep"))
        self.assertEqual((site.ROOT/"domain").read_text(),DESK)
        for invalid in ("http://elsewhere.test/path","http://user@desk.example","http://2.2.2.2","http://desk.example:0"):
            (site.ROOT/"domain").write_text(invalid)
            self.assertEqual(site.origin(),BASE)
        with patch.multiple(site,ENABLED=False,ORIGIN=""),patch.object(app,"ORIGIN",""):
            self.assertEqual(site.origin(),"")
            for url in ("http://localhost:9000","http://127.0.0.1:9000"):
                self.request(url,cookie=self.login(url))
            self.request("http://localhost:9000@wrong.test",expected=403)
            self.request(PLAIN,expected=403)
