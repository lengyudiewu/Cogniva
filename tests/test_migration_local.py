"""Content package boundaries, cursor recovery and old history conversion."""
import base64, hashlib, io, json, sqlite3, sys, tempfile, types, unittest, zipfile, zlib
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/"ops")]
import studio, archive, convert_hy1, ingest, migration_local as local, parcels, portal, meter, knowledge
SID="12345678-1234-1234-1234-123456789012"

# Stand-in for native schema initialization only. Actual database backup, merge,
# paused acknowledgement, feed validation and application code run unmodified.
class Store:
    def __init__(self,path):
        path.mkdir(parents=True,exist_ok=True)
        self.db_path=path/"state.db"
        self.db=sqlite3.connect(self.db_path)
        self.db.execute("pragma journal_mode=wal")
        fields=[k+(" INTEGER" if i in (7,8,9,11,12) else " TEXT") for i,k in enumerate(ingest.COLUMNS.split(","))]
        self.db.execute("create table if not exists ingest_cursor("+",".join(fields)+",primary key(harness,native_session_id))")
    def close(self):self.db.close()

def workspace():
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    studio.dbinit(db)
    db.executescript("CREATE TABLE owner(zone); INSERT INTO owner VALUES(NULL); CREATE TABLE external_members(kind,agent,name);")
    return db

class Test(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        archive.FEED=ingest.FEED=self.root/"feed"
        archive.FEED.mkdir()
        archive.ROOT=archive.FEED/"sessions"
        archive.ACTIVE=archive.FEED/"active"
        ingest.HOME=self.root/"native"
        self.enterContext(patch.object(local.viking,"Client")).return_value.side_effect=lambda route,uri:(
            dict(uri=uri,isDir=False) if route=="fs/stat" else dict(attrs=dict(tags=[])))
        self.db=workspace()
        self.addCleanup(self.db.close)
        self.scopes=["history","compiled","settings","memory","knowledge"]
        self.meta=dict(format="cogniva-content-1",packages=[],scopes=self.scopes)
        self.output=io.BytesIO()
        self.path=archive.path(SID)
        self.block=archive.encode(SID,0,[dict(role="user",text="虚构一"),dict(role="assistant",text="答复123456789")])
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(self.block)
        db=workspace()
        self.addCleanup(db.close)
        db.execute("update owner set zone='Asia/Shanghai'")
        db.execute("insert into external_members values('dot:2','private-id','成员')")
        studio.save(db,dict(workName="作者",profile=dict(name="甲",call="乙"),model=dict(provider="Demo",id="demo"),
                            active=True,recall=["personal"]))
        portal.update(db,dict(scope="seats",value='{"seats":["abc"],"paused":true}'))
        knowledge.bookmarks(db)
        db.execute("insert into library_stars(role,uri,ts) values('owner','viking://resources/library/demo.md',100)")
        self.cid=studio.chats(db,"new",{"persona":"workbench"})["id"]
        db.execute("update chats set title='记录',folder='虚构',archived=12,pin=1,session='private'")
        db.execute("insert into turns(chat,question,answer,ts) values(?,?,?,?)",(self.cid,"问题","答复",12))
        src=Store(self.root/"source")
        self.addCleanup(src.close)
        offset=len(self.block.splitlines(keepends=True)[0])
        row=("codex",SID,"import__codex__"+SID,"byte_offset",json.dumps(dict(offset=offset,inode=1647995),separators=(",",":")),
             "/feed/"+self.path.relative_to(archive.FEED).as_posix(),None,1,1,1,json.dumps(dict(offset=len(self.block),inode=1647995),separators=(",",":")),1,1,None,None)
        src.db.execute("insert into ingest_cursor values("+",".join("?"*15)+")",row)
        src.db.commit()
        backup=self.root/"backup.sqlite"
        dest=sqlite3.connect(backup)
        src.db.backup(dest)
        dest.close()
        self.assertEqual(backup.read_bytes()[18:20],b"\x02\x02")
        with zipfile.ZipFile(self.output,"w") as bundle:
            parcels.sources(bundle,db,self.meta)
            parcels.preferences(bundle,db)
            parcels.store(bundle,"state/compile.json",dict(jobs=dict(wiki=dict(runs=[dict(id="receipt",status="done")],auto=True,next=1))))
            bundle.write(backup,"state/ingest.sqlite")
            parcels.store(bundle,"manifest.json",self.meta)
        self.path.unlink()
        ingest.publish_cursors()
        self.bundle=zipfile.ZipFile(self.output)
        self.addCleanup(self.bundle.close)

    def call(self,apply=False,scopes=None):
        with patch.dict(sys.modules,{"openviking.ingest.cursor_store":types.SimpleNamespace(CursorStore=Store)}), \
             patch.object(local.time,"sleep",lambda _:ingest.restore_cursors()):
            return local.run(self.db,self.bundle,self.meta,scopes or self.scopes,apply=apply)

    def test_failed_pause_and_retry(self):
        archive.switch(True)
        generation=archive.ACTIVE.read_text()
        ingest.snapshot("failed",generation)
        self.assertTrue(archive.state()["enabled"])
        with self.assertRaisesRegex(studio.Issue,"api.archive_inactive"):
            archive.accept(SID,0,[dict(role="user",text="x")],generation)
        self.assertEqual(archive.switch(False)["state"],"pausing")
        ingest.publish_cursors()
        self.assertEqual(archive.state()["state"],"paused")
        self.assertEqual(archive.switch(True)["state"],"starting")
        with self.assertRaises(studio.Issue):
            archive.accept(SID,0,[dict(role="user",text="x")],generation)

    def test_device_failure_pause_and_reenable(self):
        import desktop
        self.enterContext(patch.object(desktop,"recent",return_value=True))
        secret="s"*64
        key=hashlib.sha256(secret.encode()).hexdigest()
        desktop.init(self.db)
        self.db.execute("INSERT INTO desktop(slot,feed_status,machine,fingerprint,roots) VALUES(1,?,'demo',?,?)",
                        (json.dumps(dict(seen=2)),key,json.dumps(["*"])))
        archive.switch(True)
        archive.authorize(self.db,True,key[:20])
        self.assertTrue(archive.poll(self.db,dict(seen=2),secret))
        generation=archive.ACTIVE.read_text()
        with patch.object(knowledge,"settings",return_value=dict(model="fixture")):
            self.assertEqual(knowledge.handle(self.db,"capture",dict(enable="1"))["generation"],generation)
        self.assertTrue(archive.device_status(self.db)["enabled"])
        ingest.snapshot("failed",archive.ACTIVE.read_text())
        with patch.object(knowledge,"settings",return_value=dict(model=None)):
            self.assertFalse(archive.poll(self.db,dict(seen=3),secret))
            with self.assertRaisesRegex(studio.Issue,"api.object_denied"):
                archive.receive(self.db,dict(id=SID),secret)
            self.assertEqual(knowledge.handle(self.db,"capture",dict(enable="0"))["state"],"pausing")
        ingest.publish_cursors()
        self.assertEqual(archive.state()["state"],"paused")
        archive.switch(True)
        self.assertFalse(archive.poll(self.db,dict(seen=3),secret))
        self.assertFalse(archive.device_status(self.db)["enabled"])

    def test_stalled_start(self):
        archive.switch(True)
        expiry=archive.ACTIVE.stat().st_mtime+60
        with patch.object(archive.time,"time",return_value=expiry):
            self.assertEqual(archive.state()["state"],"failed")
            self.assertFalse(archive.active_generation())

    def test_verify_prefix(self):
        archive.switch(True)
        self.path.write_bytes(self.block)
        for i,(role,text) in enumerate((("user","虚构一"),("assistant","答复123456789"))):
            result=archive.accept(SID,i,dict(verify=[dict(role=role,text=text)]))
            self.assertEqual(result,dict(offset=2,verified=i+1))
        with self.assertRaisesRegex(studio.Issue,"api.archive_mismatch"):
            archive.accept(SID,1,dict(verify=[dict(role="assistant",text="different")]))
        self.assertEqual(self.path.read_bytes(),self.block)

    def test_archive_cycle_query_and_pause(self):
        generation=archive.switch(True)["generation"]
        self.assertTrue(generation)
        self.assertEqual(archive.accept(SID,0,None,generation=""),dict(offset=0,generation=generation))
        first=[dict(role="user",text="first")]
        self.assertTrue(archive.accept(SID,0,first,generation=generation)["written"])
        self.assertFalse(archive.switch(False)["generation"])
        with self.assertRaisesRegex(studio.Issue,"api.archive_inactive"):
            archive.accept(SID,1,first,generation=generation)
        ingest.publish_cursors()
        current=archive.switch(True)["generation"]
        self.assertNotEqual(generation,current)
        saved=self.path.read_bytes()
        # Reject even a byte-identical retry or prefix check from the old cycle.
        for stale in ("",generation):
            for start,items in ((0,dict(verify=first)),(0,first),(1,first)):
                with self.assertRaisesRegex(studio.Issue,"api.archive_changed"):
                    archive.accept(SID,start,items,generation=stale)
        with self.assertRaisesRegex(studio.Issue,"api.archive_changed"):
            archive.accept(SID,0,None,generation=generation)
        self.assertEqual(self.path.read_bytes(),saved)
        self.assertEqual(archive.accept(SID,0,None,generation=""),dict(offset=1,generation=current))
        self.assertEqual(archive.accept(SID,0,dict(verify=first),generation=current)["verified"],1)
        self.assertTrue(archive.accept(SID,1,first,generation=current)["written"])

    def test_archive_cycle_guarded_by_append_lock(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        archive.switch(True)
        generation=archive.active_generation()
        attempting=Event()
        def blocked():
            attempting.set()
            return archive.accept(SID,0,[dict(role="user",text="old")],generation=generation)
        with ThreadPoolExecutor(1) as pool:
            with archive.LOCK:
                future=pool.submit(blocked)
                self.assertTrue(attempting.wait(timeout=5))
                archive.ACTIVE.write_text("another-cycle")
            with self.assertRaisesRegex(studio.Issue,"api.archive_changed"):future.result(timeout=5)
        self.assertFalse(self.path.exists())

    def test_archive_race_two_browser_uploads(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        self.enterContext(patch.object(knowledge,"settings",return_value=dict(model="fixture")))
        archive.switch(True)
        for n,prefix in enumerate(([],[dict(role="user",text="same")])):
            with self.subTest(prefix=len(prefix)):
                sid=SID[:-1]+str(n)
                generation=archive.active_generation()
                def send(start=0,items=None):
                    return knowledge.handle(None,"import",dict(id=sid,offset=start,items=json.dumps(items),generation=generation))
                if prefix:send(items=prefix)
                ready=Barrier(2,timeout=5)
                def upload(label):
                    start=send()["offset"]
                    if prefix:self.assertEqual(send(0,dict(verify=prefix))["verified"],start)
                    ready.wait()
                    try:
                        for size in (80,2):
                            ack=send(start,[dict(role="user",text=label)]*size)
                            self.assertEqual(ack["offset"],start+size)
                            start=ack["offset"]
                    except studio.Issue as exc:
                        return str(exc)
                    return label
                with ThreadPoolExecutor(2) as pool:
                    results=list(pool.map(upload,("A","B")))
                self.assertEqual(results.count("api.archive_mismatch"),1,results)
                winner=next(label for label in results if label in ("A","B"))
                expected=archive.encode(sid,0,prefix+[dict(role="user",text=winner)]*82)
                self.assertEqual(archive.path(sid).read_bytes(),expected)

    def test_archive_race_lost_ack_and_wrong_offsets(self):
        archive.switch(True)
        first=[dict(role="user",text="same",timestamp="2026-01-01T10:00:00Z")]
        ack=archive.accept(SID,0,first)
        original=self.path.read_bytes()
        self.assertEqual(ack,dict(offset=1,written=True))
        self.assertEqual(archive.accept(SID,0,None),dict(offset=1,generation=archive.active_generation()))
        self.assertEqual(archive.accept(SID,0,first),dict(offset=1,verified=1,written=False))
        for other in (dict(text="else"),dict(role="assistant"),dict(timestamp="2026-01-02T10:00:00Z")):
            with self.assertRaisesRegex(studio.Issue,"api.archive_mismatch"):
                archive.accept(SID,0,[dict(first[0],**other)])
        for start,batch in ((2,first),(0,first*2)):
            with self.assertRaisesRegex(studio.Issue,"api.object_conflict"):
                archive.accept(SID,start,batch)
        self.assertEqual(self.path.read_bytes(),original)
        self.assertEqual(archive.accept(SID,1,first),dict(offset=2,written=True))
        with self.assertRaisesRegex(studio.Issue,"api.object_conflict"):
            archive.accept(SID,0,first)
        self.assertEqual(archive.accept(SID,1,first),dict(offset=2,verified=2,written=False))
        self.assertEqual(archive.position(self.path),2)

    def test_archive_race_desktop_and_web(self):
        archive.switch(True)
        self.enterContext(patch.object(archive,"approved",return_value=dict(memory="",feed=archive.active_generation())))
        self.enterContext(patch.object(knowledge,"settings",return_value=dict(model="fixture")))
        def device(offset=0,items=None):
            return archive.receive(self.db,dict(id=SID,offset=offset,items=items),"fixture")
        start=device()["offset"]
        web=[dict(role="assistant",text="web")]
        other=[dict(role="assistant",text="desktop")]
        archive.accept(SID,start,web)
        with self.assertRaisesRegex(studio.Issue,"api.archive_mismatch"):device(start,other)
        self.assertEqual(device(start,web),dict(offset=1,verified=1,written=False))
        self.assertEqual(device(1,other),dict(offset=2,written=True))
        with self.assertRaisesRegex(studio.Issue,"api.archive_mismatch"):archive.accept(SID,1,web)
        self.assertEqual(self.path.read_bytes(),archive.encode(SID,0,web+other))

    def test_avatar_and_activation(self):
        studio.save(self.db,dict(active=True,model=dict(id="local"),profile=dict(name="keep",call="",style="")))
        settings=dict(profile=dict(avatar="/avatar-01.svg",name="new",call="昵称",style="短句"),
                      workAvatar="/motion-cloud.svg",workStyle="简短")
        with patch.object(studio,"write") as write:
            local.settings(self.db,settings,local.Result(False))
            write.assert_not_called()
            local.settings(self.db,settings,local.Result(True))
            cfg=studio.config(self.db)
            self.assertEqual(cfg["profile"],dict(name="keep",call="昵称",style="短句",avatar="/avatar-01.svg"))
            self.assertEqual(cfg["workAvatar"],settings["workAvatar"])
            self.assertEqual(write.call_args.args[1]["workStyle"],settings["workStyle"])
            knowledge.bookmarks(self.db)
            with patch.object(parcels,"store") as store:
                parcels.preferences(None,self.db)
                self.assertEqual(store.call_args.args[2]["workStyle"],settings["workStyle"])
            self.assertEqual(write.call_args.args[1]["rev"],cfg["rev"])
            self.assertEqual(write.call_args.args[1]["model"],dict(id="local"))
            local.settings(self.db,settings,local.Result(True))
            write.assert_called_once()
            with self.assertRaisesRegex(studio.Issue,"api.backup_corrupt"):
                local.settings(self.db,dict(workAvatar="/unknown.svg"),local.Result(False))

    def test_bookmark_names(self):
        knowledge.bookmarks(self.db)
        uri="viking://resources/library/id.md"
        self.db.execute("insert into library_stars values(?,?,?,?,?,?)",("owner",uri,1,"原题","reference","dot"))
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,"w") as b:parcels.preferences(b,self.db)
        with zipfile.ZipFile(raw) as b:star=json.loads(b.read("workspace/preferences.json"))["saved"][0]
        self.assertEqual(star["label"],"原题")
        self.db.execute("delete from library_stars")
        with patch.object(local.viking,"Client") as client:
            client.return_value.side_effect=lambda route,uri:dict(uri=uri,isDir=False) if route=="fs/stat" else dict(
                attrs=dict(tags=["title=本地标题","by=codex"]))
            local.settings(self.db,dict(saved=[star]),local.Result(True))
        item=knowledge.listing(self.db,None,"owner",dict(shelf="stars",query="本地标题"))["items"][0]
        self.assertEqual((item["title"],item["author"]),("本地标题","codex"))

    def backup(self):
        self.db.execute("CREATE TABLE occurrences(id,state,route,detail,bytes,checksum,kind)")
        uid="a"*32
        self.db.execute("insert into occurrences(id,state,kind) values(?,'working','backup')",(uid,))
        target=self.root/"sealed.zip"
        self.enterContext(patch.object(parcels,"location",return_value=target))
        self.enterContext(patch.object(parcels.os,"fchmod",create=True))
        client=self.enterContext(patch.object(parcels.viking,"Client"))
        client.return_value.ls.return_value={"result":[]}
        self.enterContext(patch.object(parcels.time,"sleep",lambda _:ingest.checkpoint()))
        return uid,target

    def test_recover_sealed(self):
        uid,target=self.backup()
        replace=Path.replace
        def crash(path,dest):
            replace(path,dest)
            if dest==target:raise SystemExit
        with patch.object(Path,"replace",crash),self.assertRaises(SystemExit):
            parcels.build(self.db,uid,["settings"])
        self.db.rollback()
        original=target.read_bytes()
        target.write_bytes(original[:-1]+bytes([original[-1]^1]))
        parcels.recover(self.db)
        self.assertEqual(self.db.execute("select state from occurrences").fetchone()[0],"working")
        target.write_bytes(original)
        parcels.recover(self.db)
        self.assertEqual(b"".join(parcels.download(self.db,dict(id=uid))),original)

    def test_recover_before_rename(self):
        uid,target=self.backup()
        with patch.object(Path,"replace",side_effect=SystemExit),self.assertRaises(SystemExit):
            parcels.build(self.db,uid,["settings"])
        self.assertFalse(target.exists())
        parcels.recover(self.db)
        parcels.recover(self.db)
        self.assertTrue(zipfile.is_zipfile(target))
        self.assertEqual(self.db.execute("select state from occurrences").fetchone()[0],"done")

    def test_pause_requires_ack_even_if_worker_has_not_polled(self):
        ingest.snapshot("paused")
        archive.switch(True)
        self.assertEqual(archive.switch(False)["state"],"pausing")
        ingest.publish_cursors()
        self.assertEqual(archive.state()["state"],"paused")

    def test_transfers_exclude_each_other_without_reactivating(self):
        with archive.transfer(restore=True):
            with self.assertRaisesRegex(studio.Issue,"api.migration_busy"):archive.switch(True)
            with self.assertRaisesRegex(studio.Issue,"api.migration_busy"),archive.transfer():pass
            self.assertFalse(archive.ACTIVE.exists())
        self.assertTrue(archive.switch(True)["enabled"])

    def test_legacy_saved_item_missing(self):
        uri="viking://resources/library/offline.md"
        star=dict(role="owner",uri=uri,ts=1)
        with patch.object(local.viking,"Client",side_effect=OSError):
            out=local.Result(True)
            local.settings(self.db,dict(saved=[star]),out)
        self.assertIn("api.migration_unlinked",out["warnings"])
        self.assertEqual(self.db.execute("select uri from library_stars").fetchone()[0],uri)

    def test_large_escaped_message_position(self):
        archive.switch(True)
        msg=dict(role="user",text="\x01"*100000)
        archive.accept(SID,0,[msg])
        self.assertEqual(archive.position(self.path),1)
        self.assertEqual(archive.accept(SID,0,dict(verify=[msg]))["verified"],1)

    def test_unowned_building_is_untouched(self):
        uid,target=self.backup()
        temp=target.with_suffix(".building")
        temp.write_bytes(b"previous")
        with self.assertRaises(FileExistsError):parcels.build(self.db,uid,["settings"])
        self.assertEqual(temp.read_bytes(),b"previous")

    def test_stale_worker_is_not_accepting(self):
        archive.switch(True)
        with patch.object(ingest.time,"time",return_value=1):ingest.snapshot("watching",archive.ACTIVE.read_text())
        self.assertEqual(archive.state()["state"],"failed")
        self.assertFalse(archive.active_generation())
        self.assertTrue(archive.state()["enabled"])

    def test_recovery_rejects_unsealed(self):
        uid,target=self.backup()
        with zipfile.ZipFile(target,"w") as bundle:parcels.store(bundle,"manifest.json",self.meta)
        parcels.recover(self.db)
        self.assertEqual(self.db.execute("select state from occurrences").fetchone()[0],"working")
        with self.assertRaisesRegex(studio.Issue,"api.backup_missing"):parcels.download(self.db,dict(id=uid))

    def test_unrelated_avatar_only_does_not_restart_assistant(self):
        studio.save(self.db,dict(active=True,profile=dict(name="keep",call="keep",style="keep")))
        with patch.object(studio,"write") as write:
            local.settings(self.db,dict(profile=dict(avatar="data:image/png;base64,QQ==",style="other")),local.Result(True))
            write.assert_not_called()
        self.assertEqual(studio.config(self.db)["profile"]["style"],"keep")

    def test_snapshot_drift(self):
        self.call(True)
        uid,target=self.backup()
        sources=parcels.sources
        def advance(*args):
            sources(*args)
            db=sqlite3.connect(ingest.HOME/"cursors/state.db")
            self.addCleanup(db.close)
            db.execute("update ingest_cursor set last_appended_count=22")
            db.commit()
        with patch.object(parcels,"sources",advance),self.assertRaisesRegex(studio.Issue,"api.backup_changed"):
            parcels.build(self.db,uid,["history"])
        self.assertFalse(target.exists())

    def archive_item(self):
        import migration, migration_ov
        from test_migration_ov import Model,make
        root="viking://user/archive/sessions"
        leaf="import__codex__"+SID+"/messages.jsonl"
        model=Model()
        self.enterContext(patch.object(migration_ov,"request",model.request))
        self.enterContext(patch.object(migration_ov.viking,"Client",side_effect=model.client))
        self.enterContext(patch.dict(sys.modules,{"openviking.ingest.cursor_store":types.SimpleNamespace(CursorStore=Store)}))
        self.enterContext(patch.object(local.time,"sleep",lambda _:ingest.restore_cursors()))
        bundle,meta=make({root:{leaf:"new"}})
        path=self.root/"t.zip"
        with bundle,zipfile.ZipFile(path,"w") as z:
            for source in [bundle,self.bundle]:
                for name in source.namelist():
                    if name!="manifest.json":z.writestr(name,source.read(name))
            parcels.store(z,"manifest.json",meta)
        return model,root+"/"+leaf,dict(kind="content",path=path,meta=meta,size=path.stat().st_size)

    def test_remote_session_conflict(self):
        import migration
        model,uri,item=self.archive_item()
        model.store(uri,b"old")
        for apply in (False,True):
            report=migration.run(self.db,item,dict(scopes="history"),apply)
            self.assertEqual(report["added"],1) # independent workspace chat only
            self.assertFalse(self.path.exists())
            self.assertFalse(ingest.HOME.exists())

    def test_local_session_conflict(self):
        import migration
        model,uri,item=self.archive_item()
        self.path.write_bytes(b"different")
        report=migration.run(self.db,item,dict(scopes="history"),True)
        self.assertNotIn(uri,model.files)
        self.assertEqual(report["added"],1)
        self.assertFalse(ingest.HOME.exists())

    def test_local_conflict_keeps_other_archive_session(self):
        import migration
        from test_migration_ov import make
        model,uri,item=self.archive_item()
        root="viking://user/archive/sessions"
        sibling="import__codex__"+SID[:-1]+"3/messages.jsonl"
        z,meta=make({root:{uri[len(root)+1:]:"new",sibling:"sibling"}})
        with z,zipfile.ZipFile(item["path"],"w") as bundle:
            for source in [z,self.bundle]:
                for name in source.namelist():
                    if name!="manifest.json":bundle.writestr(name,source.read(name))
            parcels.store(bundle,"manifest.json",meta)
        item.update(meta=meta,size=item["path"].stat().st_size)
        self.path.write_bytes(b"different")
        self.assertEqual(migration.run(self.db,item,dict(scopes="history"),False),
                         migration.run(self.db,item,dict(scopes="history"),True))
        self.assertEqual(model.files,{root+"/"+sibling:b"sibling"})

    def test_disconnected_chunk_rechecks_position(self):
        import migration
        data=self.output.getvalue()
        self.enterContext(patch.dict(migration.uploads,{}))
        self.enterContext(patch.object(migration,"schedule_cleanup"))
        def handle(action,payload,env=None):return migration.handle(self.db,self.root,"sid",action,payload,env or {})
        item=handle("begin",dict(kind="content",size=len(data)))
        def chunk(offset,block):
            return handle("chunk",{},{"CONTENT_LENGTH":str(len(block)),"HTTP_X_OFFSET":str(offset),
                        "HTTP_X_UPLOAD_ID":item["id"],"wsgi.input":io.BytesIO(block)})
        chunk(0,data[:50])
        with self.assertRaisesRegex(studio.Issue,"api.migration_offset"):chunk(0,data[:50])
        self.assertEqual(handle("status",{})["offset"],50)
        self.assertEqual(chunk(50,data[50:])["offset"],len(data))
        handle("cancel",item)

    def test_session_only_archive_requires_pause(self):
        import migration
        from test_migration_ov import make
        model,uri,item=self.archive_item()
        root="viking://user/archive/sessions"
        z,meta=make({root:{uri[len(root)+1:]:"new"}})
        with z,zipfile.ZipFile(item["path"],"w") as bundle:
            for name in z.namelist():bundle.writestr(name,z.read(name))
            bundle.writestr("workspace/conversations.jsonl",b"")
        item.update(meta=meta,size=item["path"].stat().st_size)
        archive.switch(True)
        with self.assertRaisesRegex(studio.Issue,"api.migration_pause_feed"):
            migration.run(self.db,item,dict(scopes="history"),True)
        self.assertFalse(model.files)

    def test_conflict_appearing_during_preflight(self):
        import migration, migration_ov
        model,uri,item=self.archive_item()
        model.store(uri,b"new")
        check=migration_ov.archive_conflicts
        def changed(*args):
            check(*args)
            model.store(uri,b"changed")
        with patch.object(migration_ov,"archive_conflicts",changed):
            migration.run(self.db,item,dict(scopes="history"),True)
        self.assertFalse(self.path.exists())
        self.assertFalse(ingest.HOME.exists())

    def test_bookmark_follows_verified_skill_copy(self):
        import migration, migration_ov
        from test_migration_ov import make,Model
        model=Model()
        self.enterContext(patch.object(migration_ov,"request",model.request))
        self.enterContext(patch.object(migration_ov.viking,"Client",side_effect=model.client))
        z,meta=make({knowledge.SKILLS:{"fern/SKILL.md":"leaf"}},scopes=["settings","memory"])
        path=self.root/"skills.zip"
        star=dict(role="owner",uri=knowledge.SKILLS+"/fern/SKILL.md",ts=123)
        with z,zipfile.ZipFile(path,"w") as bundle:
            for filename in z.namelist():bundle.writestr(filename,z.read(filename))
            parcels.store(bundle,"workspace/preferences.json",dict(saved=[star]))
        item=dict(kind="content",id="item",meta=meta,path=path,size=path.stat().st_size)
        data=dict(scopes="memory,settings")
        preview=migration.run(self.db,item,data,False)
        self.assertEqual(migration.run(self.db,item,data,True),preview)
        saved=self.db.execute("SELECT uri,label FROM library_stars").fetchone()
        self.assertEqual(saved["uri"],migration_ov.RECOVERED+"/team-fern.md")
        self.assertIn("fern",saved["label"])
        self.assertEqual(migration.run(self.db,item,data,True)["added"],0)
        self.assertNotIn(star["uri"],model.files)

    def test_native_second_package_lost_ack(self):
        import migration
        from test_migration_ov import make,Model,LIB,M
        import migration_ov
        model=Model()
        self.enterContext(patch.object(migration_ov,"request",model.request))
        self.enterContext(patch.object(migration_ov.viking,"Client",side_effect=model.client))
        z,meta=make({LIB:{"one.md":"one"},M:{"group/two.md":"two"}})
        path=self.root/"second.zip"
        with z:path.write_bytes(z.fp.getvalue())
        item=dict(kind="content",id="item",meta=meta,path=path,size=path.stat().st_size)
        self.enterContext(patch.dict(migration.uploads,{"sid":item}))
        data=dict(id="item",scopes="knowledge,memory")
        def handle(action):return migration.handle(self.db,self.root,"sid",action,data,{})
        data["proof"]=handle("preview")["proof"]
        model.stop="branch"
        with self.assertRaisesRegex(studio.Issue,"api.migration_partial"):handle("apply")
        self.assertTrue(handle("status")["partial"])
        self.assertEqual(len(model.files),2)
        preview=handle("preview")
        self.assertEqual((preview["added"],preview["skipped"]),(0,2))
        data["proof"]=preview["proof"]
        self.assertEqual(handle("apply")["added"],0)
        self.assertEqual(len(model.files),2)

    def test_fork_uses_native_session_key(self):
        import migration
        from test_migration_ov import make
        model,_,item=self.archive_item()
        root="viking://user/archive/sessions"
        fork=SID[:-1]+"3"
        sid=SID+"_"+fork
        key=sid+"_"+fork
        session="import__codex__"+key
        leaf=session+"/messages.jsonl"
        path=archive.path(sid)
        name="feed/"+path.relative_to(archive.FEED).as_posix()
        raw=archive.encode(sid,0,[dict(role="user",text="fork")])
        src=Store(self.root/"fork")
        self.addCleanup(src.close)
        row=list(local.cursors(self.bundle)[SID])
        row[1],row[2],row[4],row[5]=key,session,json.dumps(dict(offset=0)),"/"+name
        row[10]=json.dumps(dict(offset=len(raw)))
        src.db.execute("insert into ingest_cursor values("+",".join("?"*15)+")",row)
        src.db.commit()
        z,meta=make({root:{leaf:"new"}})
        with z,zipfile.ZipFile(item["path"],"w") as bundle:
            for filename in z.namelist():bundle.writestr(filename,z.read(filename))
            bundle.writestr("workspace/conversations.jsonl",b"")
            bundle.writestr("state/ingest.sqlite",src.db.serialize())
            bundle.writestr(name,raw)
        item.update(meta=meta,size=item["path"].stat().st_size)
        model.store(root+"/"+leaf,b"different")
        self.assertEqual(migration.run(self.db,item,dict(scopes="history"),True)["added"],0)
        self.assertFalse(path.exists())
        self.assertFalse(ingest.HOME.exists())

    def test_partial_import_repreview(self):
        import migration
        model,uri,item=self.archive_item()
        item.update(id="item",preview=("proof","history"))
        self.enterContext(patch.dict(migration.uploads,{"sid":item}))
        data=dict(id="item",scopes="history",proof="proof")
        def handle(action):return migration.handle(self.db,self.root,"sid",action,data,{})
        with patch.object(local.os,"link",side_effect=OSError("simulated")),self.assertRaisesRegex(studio.Issue,"api.migration_partial"):
            handle("apply")
        self.assertIn(uri,model.files)
        with self.assertRaisesRegex(studio.Issue,"api.migration_stale"):handle("apply")
        preview=handle("preview")
        data["proof"]=preview.pop("proof")
        self.assertEqual(handle("apply"),preview)
        self.assertEqual(self.path.read_bytes(),self.block)

    def test_roundtrip(self):
        before=list(self.db.iterdump())
        index=(archive.FEED/"paused.json").read_bytes()
        self.db.execute("pragma query_only=on")
        preview=self.call()
        self.assertEqual(list(self.db.iterdump()),before)
        self.assertEqual((archive.FEED/"paused.json").read_bytes(),index)
        self.assertFalse(self.path.exists())
        self.db.execute("pragma query_only=off")
        self.assertEqual(preview,self.call(True))
        again=self.call(True)
        self.assertEqual((again["added"],again["conflicts"],again["skipped"]),(0,0,preview["added"]))
        self.assertEqual(archive.position(self.path),2)
        self.assertFalse(archive.ACTIVE.exists())
        self.assertEqual(archive.state()["pending"],1)
        self.assertEqual(studio.chats(self.db,"read",dict(id=self.cid))["messages"],[dict(question="问题",answer="答复")])
        self.assertEqual(studio.chats(self.db,"list",dict(persona="workbench"))["folders"],["虚构"])
        self.assertEqual(self.db.execute("select session from chats").fetchone()[0],"")
        self.assertEqual(studio.config(self.db),dict(profile=dict(name="甲",call="乙"),workName="作者"))
        self.assertTrue(portal.prefs(self.db)["paused"])
        self.assertEqual(local.summary(self.db),dict(members=[dict(provider="dot",name="成员")],models=[dict(role="main",id="demo")],compiled=[dict(job="wiki",count=1)]))
        self.assertFalse(self.db.execute("select * from external_members").fetchall())
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as b:parcels.preferences(b,self.db)
        with zipfile.ZipFile(buf) as b:
            prefs=json.loads(b.read("workspace/preferences.json"))
            self.assertEqual(prefs["members"],local.summary(self.db)["members"])
            self.assertEqual(prefs["models"]["main"]["id"],"demo")
        status=local.include_receipts(self.db,dict(jobs=dict(wiki=dict(runs=[],auto=False))))
        self.assertEqual(status["jobs"]["wiki"],dict(auto=False,runs=[dict(id="receipt",status="done")]))
    def test_selective(self):
        studio.save(self.db,dict(workName="原",active=False))
        self.call(True,["history"])
        self.assertEqual(archive.state()["pending"],1)
        self.assertEqual(local.summary(self.db)["compiled"],[])
        self.assertEqual(studio.config(self.db),dict(workName="原",active=False))
        self.assertEqual(local.summary(self.db)["members"],[])
        self.call(True,["compiled"])
        self.assertEqual(archive.state()["pending"],1)
        self.assertEqual(self.call(True,["settings"])["conflicts"],1)
        self.assertEqual(studio.config(self.db)["workName"],"原")
    def test_conflicts(self):
        self.path.write_bytes(b"different")
        self.db.execute("insert into chats(id,title) values(?,?)",(self.cid,"keep"))
        r=self.call(True)
        self.assertEqual(r["conflicts"],3)
        self.assertIn("记录",r["items"])
        self.assertEqual(self.path.read_bytes(),b"different")
        self.assertFalse(ingest.HOME.exists())
        self.assertEqual(self.db.execute("select title from chats").fetchone()[0],"keep")
    def test_active(self):
        archive.ACTIVE.write_text("generation")
        for apply in (False,True):
            with self.assertRaisesRegex(studio.Issue,"api.migration_pause_feed"):self.call(apply)
        self.assertFalse(self.db.execute("select * from chats").fetchall())
        self.assertEqual(self.call(scopes=["compiled"])["added"],1)
        self.assertFalse(self.path.exists())
        self.assertEqual(archive.ACTIVE.read_text(),"generation")
    def test_interruption(self):
        with patch.object(local.os,"link",side_effect=OSError("simulated")):
            with self.assertRaises(OSError):self.call(True)
        self.db.rollback()
        self.assertFalse(self.path.exists())
        self.assertEqual(archive.state()["pending"],1)
        result=self.call(True)
        self.assertEqual(result["conflicts"],0)
        self.assertEqual(self.path.read_bytes(),self.block)
        self.assertEqual(self.call(True)["added"],0)

    def test_cursor_conflict(self):
        self.call(True)
        db=sqlite3.connect(ingest.HOME/"cursors/state.db")
        self.addCleanup(db.close)
        db.execute("update ingest_cursor set last_appended_count=11")
        db.commit()
        ingest.publish_cursors()
        self.assertEqual(self.call(True)["items"],["cursor/"+SID])
        self.assertEqual(db.execute("select last_appended_count from ingest_cursor").fetchone()[0],11)

    def test_invalid(self):
        for item,raw in [("state/ingest.sqlite",b"bad"),("feed/../active",b"bad"),
                         ("feed/"+self.path.relative_to(archive.FEED).as_posix(),self.block[:-2])]:
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,"w") as b:
                for k in self.bundle.namelist():
                    if k!=item:b.writestr(k,self.bundle.read(k))
                b.writestr(item,raw)
            with zipfile.ZipFile(buf) as b:
                with self.assertRaisesRegex(studio.Issue,"api.backup_corrupt"):
                    local.run(self.db,b,self.meta,self.scopes)
            self.assertFalse(self.path.exists())
            self.assertFalse(ingest.HOME.exists())
        with self.assertRaises(studio.Issue):local.run(self.db,self.bundle,self.meta,self.scopes,policy="replace")

    def test_no_settings(self):
        self.db.execute("pragma query_only=on")
        self.assertEqual(local.summary(self.db),dict(members=[],models=[],compiled=[]))
        self.assertEqual(self.call(scopes=["knowledge","memory"])["added"],0)
        self.assertEqual(0,self.db.execute("select count(*) from sqlite_master where name='portal'").fetchone()[0])

    def test_history_export(self):
        self.call(True)
        self.db.execute("CREATE TABLE occurrences(id,state,route,detail,bytes,checksum)")
        self.db.execute("insert into occurrences(id,state) values(?,?)",("a"*32,"working"))
        target=self.root/"history.zip"
        with patch.object(parcels,"location",return_value=target), \
             patch.object(parcels.os,"fchmod",create=True), \
             patch.object(parcels.viking,"Client") as client, \
             patch.object(parcels.time,"sleep",lambda _:ingest.checkpoint()):
            client.return_value.ls.return_value={"result":[]}
            parcels.build(self.db,"a"*32,["history"])
        with zipfile.ZipFile(target) as b:
            meta=json.loads(b.read("manifest.json"))
            self.assertTrue(meta["checkpoint"])
            self.assertIn("state/ingest.sqlite",b.namelist())
            self.assertNotIn("state/compile.json",b.namelist())
            r=local.run(self.db,b,meta,["history"])
            self.assertEqual((r["added"],r["skipped"],r["warnings"]),(0,3,[]))

    def test_wait_for_pause(self):
        (archive.FEED/"paused.json").unlink()
        with self.assertRaisesRegex(studio.Issue,"api.migration_pause_feed"):self.call(scopes=["history"])
        ingest.publish_cursors()
        self.assertEqual(self.call(scopes=["history"])["added"],3)

    def test_compiled_only_never_binds(self):
        other=self.block.replace("虚构一".encode(),"虚构二".encode())
        self.assertEqual(len(other),len(self.block))
        self.path.write_bytes(other)
        for scopes in (["compiled"],self.scopes):
            meta=dict(self.meta,scopes=scopes)
            r=local.run(self.db,self.bundle,meta,["compiled"],apply=True)
            if len(scopes)==1:self.assertIn("api.migration_unmatched_cursor",r["warnings"])
            self.assertFalse(ingest.HOME.exists())
        self.assertEqual(self.call(True,["history"])["conflicts"],2)
        self.assertFalse(ingest.HOME.exists())
        self.assertEqual(self.path.read_bytes(),other)

    def test_empty_history_active(self):
        archive.ACTIVE.write_text("generation")
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as b:b.writestr("workspace/conversations.jsonl",b"")
        with zipfile.ZipFile(buf) as b:
            report=local.run(self.db,b,dict(self.meta,sessions=0),["history"],apply=True)
            self.assertEqual((report["added"],report["warnings"]),(0,[]))

    def test_committed_inode(self):
        row=list(local.cursors(self.bundle)[SID])
        row[4]=row[10]
        row[7:13]=[2,0,0,None,0,0]
        with patch.object(local,"cursors",return_value={SID:row}):
            self.call(True,["history"])
            db=sqlite3.connect(ingest.HOME/"cursors/state.db")
            self.addCleanup(db.close)
            self.assertEqual(db.execute("select cursor_value,pend_cursor,last_appended_count from ingest_cursor").fetchone(),('{"offset":364}',None,2))
            # Native cursor after a local read keeps the normal rotation guard.
            current=json.dumps(dict(offset=364,inode=self.path.stat().st_ino),separators=(",",":"))
            db.execute("update ingest_cursor set cursor_value=?",(current,))
            db.commit()
            ingest.publish_cursors()
            self.assertEqual(self.call(True,["history"])["skipped"],3)
            self.assertEqual(db.execute("select cursor_value from ingest_cursor").fetchone()[0],current)

    def test_foreign_inode(self):
        self.assertEqual(len(self.block),364)
        source=local.cursors(self.bundle)[SID]
        self.assertEqual(json.loads(source[10]),dict(offset=364,inode=1647995))
        self.call(True,["history"])
        db=sqlite3.connect(ingest.HOME/"cursors/state.db")
        self.addCleanup(db.close)
        current,pending,n,baseline=db.execute("select cursor_value,pend_cursor,pend_count,pend_baseline from ingest_cursor").fetchone()
        self.assertEqual(json.loads(current),dict(offset=len(self.block.splitlines(keepends=True)[0])))
        self.assertEqual(json.loads(pending),dict(offset=364))
        self.assertEqual((n,baseline),(1,1))
        self.assertEqual(source,local.cursors(self.bundle)[SID])
        # Feed replay after the pending batch is confirmed. Match the pinned
        # JsonlLogSource inode/truncation rule with real JSONL byte boundaries.
        archive.ACTIVE.write_text("generation")
        items=[dict(role="user",text="new"),dict(role="assistant",text="reply")]
        self.assertEqual(archive.accept(SID,0,None)["offset"],2)
        with self.assertRaisesRegex(studio.Issue,"api.archive_mismatch"):archive.accept(SID,0,items)
        self.assertEqual(archive.accept(SID,2,items)["offset"],4)
        def read_indices(raw):
            c=json.loads(raw)
            start=c["offset"]
            if c.get("inode") not in (None,1648113) or start>self.path.stat().st_size:start=0
            return [r["index"] for r in map(json.loads,self.path.read_bytes()[start:].splitlines()) if r["index"]]
        self.assertEqual(read_indices(source[10]),[1,2,3,4])
        self.assertEqual(read_indices(pending),[3,4])

    def test_route(self):
        import migration
        path=self.root/"route.zip"
        path.write_bytes(self.output.getvalue())
        item=dict(path=path,size=path.stat().st_size,kind="content",meta=migration.inspect_content(path))
        data=dict(scopes="settings")
        result=migration.run(self.db,item,data,False)
        self.assertEqual(result,migration.run(self.db,item,data,True))
        self.assertEqual(migration.run(self.db,item,data,True)["added"],0)
        self.assertEqual(local.summary(self.db)["models"],[dict(role="main",id="demo")])

    def test_settings_checkpoint_survives_resource_failure(self):
        import migration, migration_resources
        for active in (True,False):
            with self.subTest(active=active), workspace() as db:
                self.addCleanup(db.close)
                studio.save(db,dict(active=active,profile={}))
                db.commit()
                path=self.root / ("test-"+str(active)+".zip")
                scopes=["settings","resources"]
                with zipfile.ZipFile(path,"w") as bundle:
                    bundle.writestr("manifest.json",json.dumps(dict(self.meta,scopes=scopes)))
                    bundle.writestr("workspace/preferences.json",json.dumps(dict(zone="Asia/Shanghai")))
                item=dict(id="test",kind="content",seen=0,path=path,size=path.stat().st_size,
                          meta=migration.inspect_content(path))
                args=dict(id="test",scopes=",".join(scopes))
                with patch.object(migration,"uploads",{"test":item}), patch.object(studio,"write") as publish:
                    def request(action,data):return migration.handle(db,self.root,"test",action,data,{})
                    def resources_step(db,bundle,out,*,settings):
                        if out.apply:raise studio.Issue("api.resource_storage")
                    with patch.object(migration_resources,"restore",side_effect=resources_step):
                        preview=request("preview",args)
                        failure="api.migration_partial" if active else "api.resource_storage"
                        with self.assertRaisesRegex(studio.Issue,failure):
                            request("apply",dict(args,proof=preview["proof"]))
                    self.assertEqual(db.execute("SELECT zone FROM owner").fetchone()[0],"Asia/Shanghai" if active else None)
                    status=request("status",{})
                    self.assertEqual(status.get("partial",False),active)
                    self.assertEqual(status.get("partialScopes"),scopes if active else None)
                    with patch.object(migration_resources,"restore"):
                        preview=request("preview",args)
                        result=request("apply",dict(args,proof=preview["proof"]))
                    self.assertEqual((result["added"],result["skipped"]),(0,1) if active else (1,0))
                    self.assertEqual(publish.call_count,int(active))

    def test_retry_migrated_settings_publication_after_upload_expires(self):
        import migration
        for expires in (False,True):
            with self.subTest(expires=expires), workspace() as db, patch.object(migration,"uploads",{}):
                self.addCleanup(db.close)
                studio.save(db,dict(active=True,profile={}))
                db.commit()
                scope=["settings","resources"]
                content=io.BytesIO()
                with zipfile.ZipFile(content,"w") as bundle:
                    bundle.writestr("manifest.json",json.dumps(dict(self.meta,scopes=scope)))
                    bundle.writestr("workspace/preferences.json",json.dumps(dict(zone="Asia/Shanghai")))

                def stage(sid,uid):
                    path=self.root/(uid+".zip")
                    path.write_bytes(content.getvalue())
                    migration.uploads[sid]=dict(id=uid,kind="content",seen=0,path=path,
                                                size=path.stat().st_size,meta=migration.inspect_content(path))

                def apply(sid,selected):
                    args=dict(id=migration.uploads[sid]["id"],scopes=selected)
                    preview=migration.handle(db,self.root,sid,"preview",args,{})
                    return migration.handle(db,self.root,sid,"apply",dict(args,proof=preview["proof"]),{})

                sid="owner"
                stage(sid,"settings-"+str(expires))
                with patch.object(studio,"write",side_effect=OSError),self.assertRaisesRegex(studio.Issue,"api.migration_partial"):
                    apply(sid,"settings")
                self.assertTrue(studio.config(db).pending_runtime)
                self.assertEqual(db.execute("SELECT zone FROM owner").fetchone()[0],"Asia/Shanghai")
                if expires:
                    migration.uploads[sid]["seen"]=0
                    with patch.object(migration.time,"monotonic",return_value=3601):
                        migration.expire()
                    self.assertNotIn(sid,migration.uploads)
                    stage(sid,"replacement")
                    latest=studio.config(db)
                    latest["model"]={"id":"newer-choice"}
                    with patch.object(studio,"write",side_effect=OSError),self.assertRaisesRegex(studio.Issue,"api.runtime_pending"):
                        studio.activate(db,latest)

                with patch.object(local.studio,"write") as publish, patch("migration_resources.restore"):
                    stage("other","resources-"+str(expires))
                    apply("other","resources")
                    publish.assert_not_called()
                    self.assertTrue(studio.config(db).pending_runtime)
                    result=apply(sid,"settings")
                    self.assertEqual((result["added"],result["skipped"]),(0,1))
                    publish.assert_called_once()
                    self.assertEqual(publish.call_args.args[1]["zone"],"Asia/Shanghai")
                    if expires:
                        self.assertEqual(publish.call_args.args[1]["model"],{"id":"newer-choice"})
                    self.assertFalse(studio.config(db).pending_runtime)

    def test_archive_line_limit_counts_json_escapes(self):
        with self.assertRaisesRegex(studio.Issue,"api.too_long"):
            archive.encode(SID,0,[dict(role="user",text="\x01"*(archive.MAX_LINE//6))])

    def test_legacy(self):
        data=[dict(id=SID,version=2,category="main",messages=[dict(role="user",content="虚构",created_at=1700000000)])]
        # HY1 allowed bodies larger than a live connector upload block.
        answer="长文片段。" * 15000
        data[0]["messages"].append(dict(role="assistant",content=answer,created_at=1700000001))
        compressed=zlib.compress(json.dumps(data).encode())
        source=self.root/("batch-"+hashlib.sha256(compressed).hexdigest()+".txt")
        source.write_bytes(b"HY1:"+base64.b64encode(compressed))
        target=self.root/"result.zip"
        convert_hy1.convert(source,target)
        with zipfile.ZipFile(target) as b:
            meta=json.loads(b.read("manifest.json"))
            result=local.run(self.db,b,meta,["history"],apply=True)
            self.assertEqual((result["added"],result["warnings"]),(1,["api.migration_no_cursor"]))
        self.assertEqual(archive.position(self.path),2)
        recovered=json.loads(self.path.read_bytes().splitlines()[-1])
        self.assertEqual(recovered["payload"]["content"][0]["text"],answer)
        source.write_bytes(b"HY1:"+base64.b64encode(b"changed"))
        with self.assertRaises(studio.Issue):convert_hy1.convert(source,self.root/"bad.zip")

if __name__=="__main__":unittest.main(verbosity=2)
