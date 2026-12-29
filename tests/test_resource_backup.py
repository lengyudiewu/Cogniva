"""Source and destination use separate accounts DBs, file stores and upload staging."""
import base64,io,json,os,sys,tempfile,unittest,uuid,zipfile
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import app,migration,parcels,plans,resources,studio,viking


class ResourceBackups(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.sid=uuid.uuid4().hex
        self.addCleanup(migration.discard,self.sid)
        for ctx in (patch.object(app,"STATE"),patch.object(resources,"ROOTS"),
                    patch.object(viking,"Client",side_effect=AssertionError("unexpected knowledge read")),
                    patch.object(migration,"schedule_cleanup")):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.select("old")
        self.payload=os.urandom(migration.CHUNK+3)
        with app.connect() as db:
            plans.schema(db)
            resources.handle(db,"storage",{"location":"extra"})
            parent=resources.handle(db,"group",{"name":"产品"})["id"]
            child=resources.handle(db,"group",{"name":"照片","parent":parent})["id"]
            resources.handle(db,"rule",dict(field="type",value="image",group=child))
            key=resources.upload(db,"封面.webp",self.payload)["id"]
            resources.handle(db,"favorite",dict(ids=[key],fav=True))
            removed=resources.upload(db,"旧版.txt",b"previous")["id"]
            resources.handle(db,"trash",dict(ids=[removed]))

    def select(self,name):
        app.STATE=self.folder/name
        resources.ROOTS=dict(local=app.STATE/"resources",extra=self.folder/(name+"-disk"))
        resources.ROOTS["extra"].mkdir(exist_ok=True)
        if not app.STATE.exists():app.initialize("offline-fixture-only")

    def backup(self,scopes="resources",scheduled=False):
        with app.connect() as db:
            if scheduled:
                ref=uuid.uuid4().hex
                route,data=plans.spec(db,dict(name="copy",kind="backup",repeat="daily",time="00:00",scopes=scopes))
                route["_proof"]=plans.proof(data["name"],data["prompt"],data["expression"])
                db.execute("INSERT INTO plan_routes(ref,job,route) VALUES(?,?,?)",(ref,"job",json.dumps(route)))
                receipt=dict(name="copy",instant="2026-11-03T00:00:00+00:00",execution="fire",prompt="",schedule=dict(expr=data["expression"]))
                with patch.object(plans,"control",return_value=receipt):
                    self.assertFalse(plans.fire(db,ref)["duplicate"])
                    self.assertTrue(plans.fire(db,ref)["duplicate"])
                uid=db.execute("SELECT id FROM occurrences WHERE job='job'").fetchone()[0]
            else:
                uid=plans.handle(db,"backup",dict(request=uuid.uuid4().hex,scopes=scopes))["id"]
            plans.process(db,"backup")
            row=db.execute("SELECT state,route,detail FROM occurrences WHERE id=?",(uid,)).fetchone()
            self.assertEqual(row["state"],"done",row["detail"])
            if "resources" in scopes:
                self.assertEqual(json.loads(row["route"])["resourceFiles"],2)
            return b"".join(parcels.download(db,{"id":uid}))

    def transfer(self,raw,scopes):
        with app.connect() as db:
            def call(op,d,env=None):
                return migration.handle(db,app.STATE,self.sid,op,d,env or {})
            uid=call("begin",dict(size=str(len(raw)),kind="content"))["id"]
            for pos in range(0,len(raw),migration.CHUNK):
                block=raw[pos:pos+migration.CHUNK]
                info=call("chunk",{},dict(CONTENT_LENGTH=str(len(block)),HTTP_X_OFFSET=str(pos),
                          HTTP_X_UPLOAD_ID=uid,**{"wsgi.input":io.BytesIO(block)}))
            self.assertEqual(set(info["scopes"]),set(scopes.split(",")))
            before=resources.listing(db)["items"]
            data=dict(id=uid,scopes=scopes)
            preview=call("preview",data)
            self.assertEqual(resources.listing(db)["items"],before)
            report=call("apply",dict(data,proof=preview.pop("proof")))
            self.assertEqual(preview,report)
            return report

    def test_manual_cross_store(self):
        raw=self.backup()
        self.select("new")
        with app.connect() as db:resources.upload(db,"新站.txt",b"keep")
        first=self.transfer(raw,"resources")
        self.assertEqual(first["resourceFiles"],2)
        self.assertGreater(first["added"],first["resourceFiles"])
        again=self.transfer(raw,"resources")
        self.assertEqual((again["added"],again["resourceFiles"]),(0,0))
        with app.connect() as db:
            state=resources.listing(db)
            self.assertEqual(state["location"],"local")
            self.assertEqual(len(state["items"]),3)
            current,=filter(lambda f:f["fav"],state["items"])
            self.assertEqual(resources.content(db,current["id"])[1],self.payload)
            self.assertEqual(sum(f["gone"] for f in state["items"]),1)
            self.assertEqual(resources.content(db,1)[1],b"keep")
            group=db.execute("SELECT name FROM resource_groups WHERE id=?",(current["group"],)).fetchone()
            self.assertEqual(group[0],"照片")

    def test_scheduled_plus_settings_and_legacy(self):
        legacy=self.backup("settings")
        with zipfile.ZipFile(io.BytesIO(legacy)) as z:
            self.assertNotIn("workspace/resources.json",z.namelist())
        with app.connect() as db:
            key=db.execute("SELECT id FROM resource_files WHERE favorite=1").fetchone()[0]
            avatar="data:image/webp;base64,"+base64.b64encode(b"RIFF0000WEBPsample").decode()
            studio.save(db,dict(active=False,profile=dict(name="Assistant",avatar=avatar)))
            resources.bind(db,"personal",key)
        raw=self.backup("resources,settings",scheduled=True)
        self.select("new")
        self.transfer(legacy,"settings")
        self.transfer(raw,"settings,resources")
        with app.connect() as db:
            saved=resources.references(db)["personal"]
            self.assertEqual(resources.content(db,saved)[1],self.payload)
            self.assertEqual(studio.config(db)["profile"]["avatar"],avatar)

    def test_snapshot_excludes_later_uploads_without_blocking_writes(self):
        import migration_resources
        export=migration_resources.export
        def concurrent(snapshot,bundle):
            with app.connect() as other:
                other.execute("PRAGMA busy_timeout=200")
                for action,args in [("purge",dict(ids=[2])),("storage",dict(location="local"))]:
                    with self.assertRaisesRegex(studio.Issue,"api.resource_busy"):
                        resources.handle(other,action,args)
                resources.upload(other,"after.txt",b"later")
            return export(snapshot,bundle)
        with patch.object(migration_resources,"export",concurrent):
            raw=self.backup()
        with app.connect() as db:
            resources.handle(db,"storage",dict(location="local"))
            self.assertEqual(len(resources.listing(db)["items"]),3)
        self.select("new")
        self.transfer(raw,"resources")
        with app.connect() as db:
            self.assertEqual(len(resources.listing(db)["items"]),2)
            row=db.execute("SELECT id,digest FROM resource_files WHERE favorite=1").fetchone()
            resources.object_path("local",row["digest"]).unlink()
        self.transfer(raw,"resources")
        with app.connect() as db:
            self.assertEqual(resources.content(db,row["id"])[1],self.payload)

    def test_missing_source_does_not_publish(self):
        with app.connect() as db:
            digest=db.execute("SELECT digest FROM resource_files WHERE favorite=1").fetchone()[0]
            resources.object_path("extra",digest).unlink()
            uid=plans.handle(db,"backup",dict(request=uuid.uuid4().hex,scopes="resources"))["id"]
            plans.process(db,"backup")
            self.assertFalse(parcels.location(uid).exists())
            self.assertNotEqual(db.execute("SELECT state FROM occurrences WHERE id=?",(uid,)).fetchone()[0],"done")
