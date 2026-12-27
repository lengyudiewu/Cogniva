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
        self.assertEqual(archive.accept(SID,0,items)["offset"],2)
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

    def test_legacy(self):
        data=[dict(id=SID,version=2,category="main",messages=[dict(role="user",content="虚构",created_at=1700000000)])]
        compressed=zlib.compress(json.dumps(data).encode())
        source=self.root/("batch-"+hashlib.sha256(compressed).hexdigest()+".txt")
        source.write_bytes(b"HY1:"+base64.b64encode(compressed))
        target=self.root/"result.zip"
        convert_hy1.convert(source,target)
        with zipfile.ZipFile(target) as b:
            meta=json.loads(b.read("manifest.json"))
            result=local.run(self.db,b,meta,["history"],apply=True)
            self.assertEqual((result["added"],result["warnings"]),(1,["api.migration_no_cursor"]))
        self.assertEqual(archive.position(self.path),1)
        source.write_bytes(b"HY1:"+base64.b64encode(b"changed"))
        with self.assertRaises(studio.Issue):convert_hy1.convert(source,self.root/"bad.zip")

if __name__=="__main__":unittest.main(verbosity=2)
