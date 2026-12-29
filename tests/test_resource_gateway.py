"""Exercise authenticated resource requests with an isolated workspace."""
import io,json,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app,studio,resources

class ResourceRequests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state=Path(tmp.name)
        for target,fields in [(app,dict(STATE=state,ORIGIN="")),(app.public_site,dict(ENABLED=False)),
                              (resources,dict(ROOTS={"local":state/"images","extra":state/"extra"}))]:
            ctx=patch.multiple(target,**fields)
            ctx.start()
            self.addCleanup(ctx.stop)
        for folder in resources.ROOTS.values():folder.mkdir()
        app.initialize("local-asset-fixture")
        with app.connect() as db:
            db.execute("UPDATE owner SET step='home',started=1")
            _,headers=app.new_session(db,int(time.time()),"http://127.0.0.1")
            self.cookie=headers[0][1].split(";")[0]

    def send(self,action,data=None,name="",login=True,expected=200,source=None,group=None):
        body=data if isinstance(data,bytes) else json.dumps(data).encode()
        env=dict(PATH_INFO="/api/resources/"+str(action),HTTP_HOST="127.0.0.1",
                 REQUEST_METHOD="GET" if data is None else "POST",HTTP_X_COGNIVA="1",
                 CONTENT_TYPE="application/octet-stream" if name else "application/json",
                 CONTENT_LENGTH=str(len(body)),HTTP_X_FILE_NAME=quote(name),
                 HTTP_COOKIE=self.cookie if login else "")
        if group is not None:env["HTTP_X_RESOURCE_GROUP"]=str(group)
        if source is not None:env["HTTP_X_RESOURCE_SOURCE"]=source
        env["wsgi.input"]=io.BytesIO(body)
        out=[]
        raw=b"".join(app.app(env,lambda status,headers:out.extend((status,dict(headers)))))
        self.assertEqual(out[0][:3],str(expected),raw[:120])
        self.headers=out[1]
        return raw if "Content-Disposition" in self.headers else json.loads(raw)

    def test_attachment(self):
        self.send("upload",b"test","a.txt",False,401)
        self.send("upload",b"test","a.pem",expected=400)
        text=b"<html>plain</html>"
        key=self.send("upload",text,"资料.html")["id"]
        self.send(key,login=False,expected=401)
        self.assertEqual(self.send(key),text)
        self.assertTrue(self.headers["Content-Disposition"].startswith("attachment"))
        self.assertEqual(self.headers["X-Content-Type-Options"],"nosniff")
        self.assertEqual(self.headers["Cache-Control"],"no-store")
        self.assertTrue(self.send("upload",text,"other.txt")["reused"])
        self.assertEqual(len(self.send("list",{})["items"]),1)

    def test_upload_group(self):
        inbox=self.send("group",{"name":"Inbox","parent":0})["id"]
        self.send("rule",{"field":"name","value":"note","group":inbox})
        self.assertEqual(self.send("upload",b"a","note.txt")["group"],inbox)
        self.assertEqual(self.send("upload",b"b","note.txt",group=0)["group"],0)
        saved=self.send("upload",b"c","other.txt",group=inbox)
        self.assertEqual(saved["group"],inbox)
        self.assertEqual(self.send("upload",b"c","duplicate.png",group=0),{**saved,"reused":True})
        self.send("upload",b"d","bad.txt",group=999,expected=400)
        self.send("upload",b"d","bad.txt",group="invalid",expected=400)
        self.assertEqual(sorted(f["group"] for f in self.send("list",{})["items"]),[0,inbox,inbox])

    def test_link_and_move(self):
        raw=b"RIFF0000WEBPfixture"
        key=self.send("upload",raw,"a.webp")["id"]
        with app.connect() as db:
            studio.link_avatar(db,"personal","data:image/webp;base64,YWJj",str(key))
        self.send("trash",{"ids":[key]},expected=400)
        self.send("storage",{"location":"extra"})
        self.assertEqual(self.send(key),raw)
        self.assertEqual(self.headers["Content-Type"],"image/webp")
        with app.connect() as db:studio.link_avatar(db,"personal","")
        self.send("trash",{"ids":[key]})
        self.send("restore",{"ids":[key]})
        self.assertEqual(self.send(key),raw)

    def test_profile_upload_is_an_avatar_only(self):
        raw=b"RIFF0000WEBPfixture"
        with app.connect() as db:
            db.execute("UPDATE owner SET step='profile'")
        key=self.send("upload",raw,"demo.webp",source="avatar")["id"]
        self.assertEqual(self.send(key),raw)
        self.assertEqual(self.send("list",{})["items"][0]["source"],"avatar")
        self.send("upload",b"test","notes.txt",expected=403)
        self.send("upload",raw,"test.txt",source="avatar",expected=400)
        self.send("upload",b"test","bad.png",source="avatar",expected=400)
        self.send("upload",raw+bytes(10*1024*1024),"large.webp",source="avatar",expected=413)
        self.send("trash",{"ids":[key]},expected=403)
        with app.connect() as db:
            db.execute("UPDATE owner SET step='check'")
        self.assertTrue(self.send("upload",raw,"another.webp",source="avatar")["reused"])
        with app.connect() as db:
            db.execute("UPDATE owner SET step='choose'")
        self.send("upload",raw,"demo.webp",source="avatar",expected=403)

    def test_avatar_conflict_preserves_the_saved_file(self):
        raw=b"RIFF0000WEBPfixture"
        key=self.send("upload",raw,"old.bin")["id"]
        self.send("trash",{"ids":[key]})
        error=self.send("upload",raw,"new.webp",source="avatar",expected=400)
        self.assertEqual(error["code"],"api.avatar_conflict")
        saved,=self.send("list",{})["items"]
        self.assertTrue(saved["gone"])
        self.assertEqual(saved["name"],"old.bin")
