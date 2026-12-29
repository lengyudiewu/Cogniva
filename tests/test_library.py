"""Boundary and UI contracts. No provider, API key or network access."""
import json, sqlite3, sys, tempfile, unittest
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import archive, cabinet, desktop, knowledge, studio, synthesis, viking

class ArchivedSessionSearch(unittest.TestCase):
    root="viking://user/archive/sessions"
    current=root+"/cx-new"
    old=root+"/import__codex__legacy"

    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        knowledge.bookmarks(self.db)

    def message(self,role="user",text=""):
        return json.dumps(dict(role=role,parts=[dict(type="text",text=text)]))

    def test_search_finds_only_visible_text_and_opens_the_original_line(self):
        hits=[dict(uri=self.old+"/history/archive_004/messages.jsonl",line=43,
                   content=self.message("assistant","中文方案 验证蓝图")),
              dict(uri=self.current+"/messages.jsonl",line=1,content=self.message(text="中文方案")),
              dict(uri=self.root+"/cx-tool/messages.jsonl",line=2,content=self.message("tool","中文方案")),
              dict(uri=self.root+"/cx-private/messages.jsonl",line=1,
                   content=json.dumps(dict(role="assistant",parts=[dict(type="tool",output="中文方案")]))),
              dict(uri=self.root+"/cx-summary/history/archive_003/summary.md",line=1,
                   content=self.message(text="中文方案")),
              dict(uri="viking://user/workbench/sessions/cx-other/messages.jsonl",line=1,
                   content=self.message(text="中文方案"))]

        def reply(route,data=None,**kwargs):
            if route=="search/grep":
                self.assertEqual(data["uri"],self.root)
                self.assertTrue(data["strict"])
                self.assertRegex(hits[0]["content"], data["pattern"])
                return dict(matches=hits,limit_reached=True)
            self.assertEqual(route,"content/read")
            self.assertTrue(kwargs["uri"].endswith("/history/archive_004/messages.jsonl"))
            self.assertEqual(kwargs["offset"],40)
            # A hidden tool line still counts for locating the proper page.
            return "\n".join([self.message(text="Before"),self.message("tool","private"),hits[0]["content"]])

        from unittest.mock import Mock
        reader=Mock(side_effect=reply)
        reader.raw.return_value=dict(result=[self.old+"/history/archive_004"],has_more=False)
        with patch.object(knowledge,"Client",return_value=reader) as factory:
            portal=knowledge.search_sessions(self.db,"中文方案")
        factory.assert_called_once_with("archive")
        self.assertTrue(portal["partial"])
        self.assertEqual({r["uri"] for r in portal["items"]},{self.old,self.current})
        matching=next(r for r in portal["items"] if r["uri"]==self.old)
        self.assertEqual((matching["segment"],matching["page"],matching["matchLine"]),("archive_004",3,43))
        self.assertEqual(matching["title"],"中文方案 验证蓝图")
        page=knowledge.session_page(reader,"archive",self.old,matching)
        self.assertEqual([m["line"] for m in page["messages"]],[41,43])
        self.assertEqual(page["messages"][-1]["text"],matching["title"])

    def test_list_titles_from_bounded_visible_archive_preview(self):
        from unittest.mock import Mock
        reader=Mock(return_value=self.message(text="Keep the indigo proof"))
        reader.ls.return_value=dict(result=[dict(uri=self.old,isDir=True)],has_more=False)
        reader.raw.return_value=dict(result=[self.old+"/history/archive_001"])
        result=knowledge.listing(self.db,reader,"archive",dict(shelf="sessions"))
        self.assertEqual(result["items"][0]["title"],"Keep the indigo proof")
        self.assertEqual(reader.call_args.kwargs["limit"],8)
        self.assertTrue(reader.call_args.kwargs["uri"].endswith("/history/archive_001/messages.jsonl"))

class RegisteredSkillSearch(unittest.TestCase):
    def test_search_opens_the_registered_skill_from_an_auxiliary_hit(self):
        root=knowledge.SKILLS
        uri=root+"/format-receipts/SKILL.md"
        def native(key,user,route,data=None,**kw):
            self.assertEqual(user,"owner")
            if route=="skills/find":
                return dict(result=dict(skills=[
                    dict(uri=root+"/format-receipts/references/template.md",skill_md_uri=uri,
                         name="format-receipts",score=.8),
                    dict(uri=root+"/blocked",skill_md_uri=root+"/blocked/SKILL.md",access="denied"),
                ]))
            self.assertEqual(route,"skills/format-receipts")
            self.assertEqual(kw["target_uri"],root)
            return dict(result=dict(content="Use the receipt template"))
        with sqlite3.connect(":memory:") as db, \
                patch.object(knowledge,"read",return_value=True), \
                patch.object(viking,"vault",return_value="fixture"), \
                patch.object(viking,"request",side_effect=native):
            self.addCleanup(db.close)
            item,=knowledge.handle(db,"list",dict(shelf="skills",query="receipt"))["items"]
            self.assertEqual(item["uri"],uri)
            self.assertFalse(item["folder"])
            detail=knowledge.handle(db,"read",dict(uri=item["uri"],role=item["role"]))
            self.assertTrue(detail["registered"])
            self.assertEqual(detail["content"],"Use the receipt template")


class ShareVersion(unittest.TestCase):
    def setUp(self):
        self.uri=viking.LIBRARY+"/demo.md"
        self.version=10**18+1
        self.body="A"
        self.acl=viking.PRIVATE
        self.events=[]
        self.enterContext(patch.object(knowledge,"read",return_value=True))
        self.enterContext(patch.object(viking,"vault",return_value="fixture"))
        self.enterContext(patch.object(viking,"request",self.transport))

    def transport(self,key,user,route,data=None,method=None,**kw):
        uri=(data or kw)["uri"]
        if route=="content/read":return dict(result=self.body,meta=dict(timestamp_version=self.version))
        if route=="fs/stat":return dict(result=dict(uri=uri))
        if route=="fs/attrs":return dict(result=dict(attrs=dict(tags=[knowledge.ORIGIN,"title=Demo"])))
        if route=="content/write":
            self.assertEqual(data["expected_timestamp_version"],self.version)
            self.assertIsNone(data["acl"])
            self.events.append("write")
            self.version+=1
            self.body=data["content"]
            return dict(result=dict(uri=uri))
        self.assertEqual(route,"acl")
        if method=="PUT":
            self.acl=viking.SHARED if data["entries"]==viking.SHARED["entries"] else viking.PRIVATE
            self.events.append(self.acl==viking.SHARED)
        return dict(result=dict(acl_mode="restricted",effective_entries=self.acl["entries"]))

    def request(self,op="read",item=None,**kw):
        d=dict(uri=self.uri,role="owner")
        if item:d.update(documentTag=item["documentTag"],version=str(item["version"]))
        if op=="save":d.update(kind="knowledge",text="B")
        from contextlib import closing
        with closing(sqlite3.connect(":memory:")) as db:
            return knowledge.handle(db,op,dict(d,**kw))

    def test_confirm_exact_document_only(self):
        first=self.request()
        self.assertEqual(first["version"],str(self.version))
        for item,fields in [(None,{}),(first,dict(uri=viking.LIBRARY+"/other.md"))]:
            with self.assertRaisesRegex(studio.Issue,"object_conflict"):self.request("share",item,value="1",**fields)
        with self.assertRaisesRegex(studio.Issue,"object_conflict"):self.request("save",version=str(self.version))
        self.body="changed with same timestamp"
        with self.assertRaisesRegex(studio.Issue,"object_conflict"):self.request("share",first,value="1")
        self.body="A"
        second=self.request("save",first)
        with self.assertRaisesRegex(studio.Issue,"object_conflict"):self.request("share",first,value="1")
        self.assertEqual(self.events,["write"])
        self.assertTrue(self.request("share",second,value="1")["shared"])

    def test_revoke_invalidates_old_confirmation_and_edit(self):
        first=self.request()
        shared=self.request("share",first,value="1")
        with self.assertRaisesRegex(studio.Issue,"object_conflict"):self.request("save",first)
        edited=self.request("save",shared)
        self.assertTrue(edited["shared"])
        self.assertFalse(self.request("share",shared,value="0")["shared"])
        with self.assertRaisesRegex(studio.Issue,"object_conflict"):self.request("save",edited)
        private=self.request()
        self.request("share",private,value="1")
        self.request("share",value="0")
        with self.assertRaisesRegex(studio.Issue,"object_conflict"):self.request("share",private,value="1")
        self.assertFalse(self.request("save",self.request())["shared"])
        self.assertEqual(self.events,[True,"write",False,True,False,"write"])

    def test_confirmed_acl_change_survives_failed_detail_read(self):
        for value in ("1","0"):
            with self.subTest(value=value):
                displayed=self.request()
                starting=len(self.events)
                def native(*args,**kw):
                    if len(self.events)>starting and args[2]=="content/read":
                        raise TimeoutError
                    return self.transport(*args,**kw)
                with patch.object(viking,"request",native):
                    result=self.request("share",displayed,value=value)
                self.assertEqual(result,dict(uri=self.uri,role="owner",readPending=True,shared=value=="1"))
                self.assertEqual(self.request()["shared"],value=="1")
        self.assertEqual(self.events,[True,False])

    def test_revoke_queues_behind_inflight_shared_save(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        writing,release,attempt=Event(),Event(),Event()
        shared=self.request("share",self.request(),value="1")
        def hold(*args,**kw):
            if args[2]=="content/write":
                writing.set()
                self.assertTrue(release.wait(4))
            return self.transport(*args,**kw)
        def revoke():
            attempt.set()
            return self.request("share",value="0")
        with patch.object(viking,"request",hold),ThreadPoolExecutor(2) as pool:
            save=pool.submit(self.request,"save",shared)
            self.assertTrue(writing.wait(3))
            revoke_job=pool.submit(revoke)
            self.assertTrue(attempt.wait(2))
            self.assertFalse(revoke_job.done())
            release.set()
            save.result()
            self.assertFalse(revoke_job.result()["shared"])
        self.assertEqual(self.events,[True,"write",False])

class CreateDocument(unittest.TestCase):
    def setUp(self):
        self.uri=viking.LIBRARY+"/Team_notes.md"
        self.docs={}
        self.writes=[]
        self.enterContext(patch.object(knowledge,"read",return_value=True))
        self.enterContext(patch.object(viking,"vault",return_value="fixture"))
        self.enterContext(patch.object(viking,"request",self.transport))

    def conflict(self,uri):
        from io import BytesIO
        from urllib.error import HTTPError
        body=dict(status="error",error=dict(code="CONFLICT",message="Target already exists: "+uri))
        return HTTPError(viking.SERVICE+"/api/v1/content/batch-write",409,"conflict",{},
                         BytesIO(json.dumps(body).encode()))

    def transport(self,key,user,route,data=None,**kw):
        if route=="content/batch-write":
            op,=data["operations"]
            uri=op["uri"]
            self.assertEqual(data,dict(root_uri=viking.LIBRARY,operations=[op],wait=True,
                                       use_snapshot=True,processing_mode="vectors_only"))
            self.assertEqual(op,dict(mode="create",if_absent=True,uri=uri,content=op["content"],
                                     tags=op["tags"],acl=viking.PRIVATE))
            self.assertEqual(op["tags"][:3],[knowledge.ORIGIN,"kind=knowledge","by=owner"])
            if uri in self.docs:raise self.conflict(uri)
            self.writes.append(uri)
            self.docs[uri]=op
            return dict(result=dict(root_uri=viking.LIBRARY,created=[uri],updated=[],
                                    unchanged=[],vector_status="complete"))
        uri=kw["uri"]
        if route=="fs/stat":return dict(result=dict(uri=uri))
        row=self.docs[uri]
        if route=="content/read":return dict(result=row["content"],meta=dict(timestamp_version=1))
        if route=="fs/attrs":return dict(result=dict(attrs=dict(tags=row["tags"])))
        self.assertEqual(route,"acl")
        return dict(result=dict(acl_mode="restricted",effective_entries=row["acl"]["entries"]))

    def create(self,title,text):
        from contextlib import closing
        with closing(sqlite3.connect(":memory:")) as db:
            return knowledge.handle(db,"save",dict(title=title,kind="knowledge",text=text))

    def test_duplicate_preserves_content_and_permissions(self):
        first=self.create("  Team   notes  ","Original")
        self.assertEqual((first["uri"],first["title"]),(self.uri,"Team   notes"))
        for acl in (viking.PRIVATE,viking.SHARED):
            self.docs[self.uri]["acl"]=acl
            for title in ("Team notes","Team_notes","  Team   notes  ","Team　notes"):
                with self.assertRaisesRegex(studio.Issue,"knowledge_exists"):self.create(title,"Other")
            self.assertEqual(self.docs[self.uri]["content"],"Original")
            self.assertEqual(self.docs[self.uri]["acl"],acl)
        self.assertEqual(self.writes,[self.uri])
        self.assertNotEqual(self.create("Different","Other")["uri"],self.uri)

    def test_uncertain_result_never_retries_or_overwrites(self):
        from io import BytesIO
        from urllib.error import HTTPError
        url=viking.SERVICE+"/api/v1/content/batch-write"
        success=dict(root_uri=viking.LIBRARY,created=[self.uri],updated=[],unchanged=[],vector_status="complete")
        busy=dict(status="error",error=dict(code="CONFLICT",details=dict(conflict_type="path_busy",retryable=True)))
        errors=[HTTPError(url,409,"busy",{},BytesIO(json.dumps(busy).encode())),
                TimeoutError(),HTTPError(url,403,"denied",{},BytesIO(b"")),
                HTTPError(url,409,"busy",{},BytesIO(b"{}")),self.conflict(self.uri+"2")]
        for result in errors+[dict(result=x) for x in (None,{},dict(success,created=[]),
                    dict(success,updated=[self.uri]),dict(success,created=[self.uri+"2"]),
                    dict(success,vector_status="failed"),dict(success,conflicts=[self.uri]))]:
            with patch.object(viking,"request",side_effect=[result]) as send:
                with self.assertRaises((studio.Issue,OSError)) as caught:self.create("Team notes","test")
                self.assertNotIn("api.knowledge_exists",caught.exception.args)
                self.assertEqual(send.call_count,1)
                self.assertEqual(send.call_args.args[2],"content/batch-write")

    def test_same_destination_serializes_creation(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        entered,attempt,release=Event(),Event(),Event()
        def hold(*args,**kw):
            if args[2]=="content/batch-write":
                entered.set()
                self.assertTrue(release.wait(4))
            return self.transport(*args,**kw)
        def second():
            attempt.set()
            return self.create(" Team_notes ","Second")
        with patch.object(viking,"request",hold),ThreadPoolExecutor(2) as pool:
            first=pool.submit(self.create,"Team notes","First")
            self.assertTrue(entered.wait(3))
            other=pool.submit(second)
            self.assertTrue(attempt.wait(2))
            self.assertFalse(other.done())
            release.set()
            self.assertEqual(first.result()["content"],"First")
            with self.assertRaisesRegex(studio.Issue,"knowledge_exists"):other.result()
        self.assertEqual(self.writes,[self.uri])

class Records(unittest.TestCase):
    def test_backup_labels_only_for_manifest_documents(self):
        import io,zipfile,parcels
        from unittest.mock import Mock
        root=viking.LIBRARY
        c=Mock()
        files=dict(entries=[dict(kind="file",path=s,sha256="digest") for s in
                            ("folder/article.md","note.md",".abstract.md","image.png")])
        def row(s):return dict(uri=root+"/"+s,tags=["kind=report","title=测试", "private=value","issue"])
        pages=[dict(result=[row("folder/article.md"),row("other.md")],has_more=True),
               dict(result=[row("note.md")],has_more=False)]
        c.ls.side_effect=pages
        with zipfile.ZipFile(io.BytesIO(),"w") as z:
            key=parcels.document_tags(z,c,root,files,"sample")
            rows=list(map(json.loads,z.read(key).splitlines()))
            self.assertEqual(rows,[dict(path=s,tags=["kind=report","title=测试"],sha256="digest")
                                   for s in ("folder/article.md","note.md")])
            self.assertEqual(c.ls.call_args.kwargs["offset"],2)
            c.ls.side_effect=[dict(result=[row("note.md")],has_more=False)]
            with self.assertRaisesRegex(studio.Issue,"api.backup_changed"):
                parcels.document_tags(z,c,root,files,"race")

    def test_search_respects_scope_tags_and_page(self):
        root=viking.LIBRARY
        names=[root+f"/{i:02d}.md" for i in range(34)]
        tag=["origin=cogniva","kind=report","by=owner"]
        def native(route,args,**options):
            self.assertEqual(args["tags"],tag)
            if route=="search/grep":
                self.assertEqual(args["pattern"],r"x\.y")
                self.assertEqual(args["uri"],root)
                return dict(files=[names[22],names[22],"viking://resources/notes/foreign.md",root+"/.hidden.md"])
            self.assertEqual(route,"search/find")
            self.assertEqual(args["limit"],500)
            chosen=names if args["target_uri"]==root else args["target_uri"]
            return dict(resources=[dict(uri=n,level=2,tags=tag) for n in chosen[:args["limit"]]])
        with sqlite3.connect(":memory:") as db:
            self.addCleanup(db.close)
            knowledge.bookmarks(db)
            rows=[]
            for i in range(1,5):
                page=knowledge.listing(db,native,"owner",dict(shelf="library",size="10",page=str(i),
                                          query="x.y",kind="report",author="owner"))
                self.assertEqual(page["more"],i<4)
                self.assertTrue(all(m["kind"]=="report" for m in page["items"]))
                rows.extend(m["uri"] for m in page["items"])
            self.assertEqual(rows,[names[22]]+names[:22]+names[23:])

    def test_agent_exact_search_never_traverses_parent(self):
        a,b,private=[viking.LIBRARY+"/"+k+".md" for k in "abc"]
        def native(route,args,**kwargs):
            if route=="search/find":
                return dict(resources=[dict(uri=u,level=2) for u in (a,b)])
            if route=="skills/find":return dict(skills=[])
            self.assertEqual(route,"search/grep")
            self.assertEqual(args["uri"],[a,b])
            return dict(files=[private,b])
        with patch.object(knowledge,"Client",return_value=native):
            rows=knowledge.collaborate("grok","knowledge_find",dict(query="target"))
            self.assertEqual([x["uri"] for x in rows],[b,a])

    def test_search_does_not_reuse_a_hit_after_denial(self):
        from urllib.error import HTTPError
        from unittest.mock import Mock
        uri=viking.LIBRARY+"/revoked.md"
        c=Mock(side_effect=[dict(resources=[dict(uri=uri,level=2)]),
                            HTTPError("",403,"denied",None,None)])
        opts=dict(target_uri=list(knowledge.ROOTS),query="revoked",limit=12)
        self.assertEqual(knowledge.document_search(c,opts,shared=True),[])

    def test_archive_numeric_order_across_pages(self):
        from unittest.mock import Mock
        c=Mock()
        uri=knowledge.shelves("archive")["sessions"]+"/sample"
        c.raw.side_effect=[dict(result=[uri+"/history/archive_1000"],has_more=True),
                           dict(result=[uri+"/history/archive_999"],has_more=False)]
        c.side_effect=["",json.dumps(dict(role="assistant",parts=[dict(type="text",text="latest")]))]
        result=knowledge.session_page(c,"archive",uri,{})
        self.assertEqual(c.raw.call_args.kwargs["offset"],1)
        self.assertEqual(result["segment"],"archive_1000")
        self.assertEqual(result["messages"][0]["text"],"latest")

    def test_native_scheduler_preserves_existing_registry_and_tuning(self):
        import prepare
        bundled={"embedding":{"dense":{"model":"bge-small-zh-v1.5","api_base":"http://indexer:8080/v1"}},
                 "storage":{"workspace":"/app/.openviking/data"}}
        custom={"shard_count":32,"publisher_separate_process":True,"callback_poll_seconds":1.5}
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"ov.conf"
            def write(target,raw):
                target.write_text(raw)
            for initial,expected in [
                (bundled,{"publisher_separate_process":False,"callback_poll_seconds":4.0}),
                ({**bundled,"expiry":custom},custom),
                ({"embedding":{"dense":{"model":"another"}}, "storage":bundled["storage"]},None),
            ]:
                path.write_text(json.dumps(initial))
                with patch.object(prepare,"save",side_effect=write) as save:
                    prepare.native_compile(path)
                    result=json.loads(path.read_text())
                    self.assertEqual(result.get("expiry"),expected)
                    self.assertTrue(result["compile_api"]["scheduler_enabled"])
                    if initial is bundled:
                        self.assertNotIn("shard_count",result["expiry"])
                        self.assertEqual(result["embedding"]["max_input_tokens"],120)
                    prepare.native_compile(path)
                    save.assert_called_once()

    def test_boundaries(self):
        p="viking://resources/library"
        for value in ["","/","/../notes","/.hidden","/%2F","/a//b","/a?x","/a#anchor","/a\\b"]:
            self.assertFalse(knowledge.allowed("owner",p+value),value)
        self.assertFalse(knowledge.allowed("personal","viking://user/workbench/memories/soul.md"))
        self.assertFalse(knowledge.allowed("owner","viking://user/personal/memories/soul.md"))
        self.assertTrue(knowledge.allowed("owner",p+"/文档.md"))
    def test_saved_title_search_on_the_server(self):
        def backend(op,uri):
            if op=="fs/stat":return {"uri":uri}
            if op=="fs/attrs":return {"attrs":{"tags":["title=潮汐月报 46%","by=dot","kind=report"]}}
            self.fail("No article body should be copied into a bookmark")
        with sqlite3.connect(":memory:") as db:
            self.addCleanup(db.close)
            db.execute("CREATE TABLE library_stars(role TEXT,uri TEXT,ts INTEGER,PRIMARY KEY(role,uri))")
            uri=viking.LIBRARY+"/edition-nonce.md"
            with patch.object(knowledge,"read",return_value=True),patch.object(knowledge,"Client",return_value=backend):
                knowledge.handle(db,"star",{"role":"owner","uri":uri,"value":"1"})
                db.executemany("INSERT INTO library_stars(role,uri,ts) VALUES('owner',?,?)",
                      [(viking.LIBRARY+"/memo-"+str(i)+".md",2**62+i) for i in range(24)])
                self.assertEqual(knowledge.listing(db,None,"owner",{"shelf":"stars"})["total"],25)
                found=knowledge.listing(db,None,"owner",{"shelf":"stars","query":"潮汐月报 46%"})
                self.assertEqual(found["total"],1)
                item=found["items"][0]
                self.assertEqual((item["uri"],item["title"],item["kind"],item["author"]),(uri,"潮汐月报 46%","report","dot"))
                knowledge.handle(db,"star",{"role":"owner","uri":uri,"value":"0"})
                self.assertFalse(knowledge.listing(db,None,"owner",{"shelf":"stars","query":"潮汐月报"})["items"])

    def test_native_pagination(self):
        class C:
            def ls(self,root,**opts):
                self.options=opts
                return dict(result=[dict(uri="viking://resources/library/a.md")],has_more=True)
        with sqlite3.connect(":memory:") as db:
            self.addCleanup(db.close)
            c=C()
            knowledge.bookmarks(db)
            r=knowledge.listing(db,c,"owner",dict(page="11",size="50",kind="knowledge"))
            self.assertEqual(c.options["offset"],500)
            self.assertEqual(c.options["limit"],50)
            self.assertEqual(c.options["tags"],["origin=cogniva","kind=knowledge"])
            self.assertTrue(r["more"])
            with self.assertRaises(studio.Issue):knowledge.listing(db,c,"owner",dict(size="-1"))
    def test_graph_requires_real_edges(self):
        evidence=["viking://resources/library/a.md","viking://user/personal/memories/soul.md"]
        statement=json.dumps({"from":"A","relation":"uses","to":"B","evidence":evidence})
        copy=synthesis.edges(statement+"\nwrong\n{}\n")
        self.assertEqual(copy["unreadable"],2)
        self.assertEqual(copy["edges"],[dict(source="A",type="uses",target="B",label="uses",refs=evidence[:1])])
    def test_archived_text_only(self):
        sid="b6108350-7a44-11e8-9c9c-2d42ddce14a7"
        for role,content in [("developer","x"),("tool","x"),("user","password=example"),("user","# AGENTS.md instructions")]:
            with self.assertRaises(studio.Issue):
                archive.encode(sid,0,[dict(role=role,text=content)])
        with self.assertRaises(studio.Issue):archive.path("../../relative")
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with patch.multiple(archive,FEED=root,ROOT=root/"sessions",ACTIVE=root/"active"):
                archive.switch(True)
                data=[dict(role="assistant",text="hello",unrelated="not included")]
                self.assertEqual(archive.accept(sid,0,data)["offset"],1)
                self.assertEqual(archive.accept(sid,0,data)["offset"],1)
                self.assertEqual(archive.accept(sid,1,data)["offset"],2)
                raw=archive.path(sid).read_text()
                self.assertEqual(raw.count("hello"),2)
                self.assertNotIn("not included",raw)
                old=archive.active_generation()
                archive.switch(False)
                archive.switch(True)
                with self.assertRaises(studio.Issue):archive.accept(sid,2,data,old)
    def test_personal_skill_never_shared_by_gateway(self):
        with patch.object(knowledge,"Client"):
            with self.assertRaises(studio.Issue):
                knowledge.collaborate("codex","knowledge_read",dict(uri="viking://user/personal/skills/test/SKILL.md"))
    def test_late_assistant_verification_preserves_operator_holds(self):
        import cloud
        from unittest.mock import Mock
        call=Mock()
        failed=dict(adapterType="hermes_gateway",lifecycleState="verifying",lifecycleError="failed",lifecycleHolds=[])
        with patch.object(studio,"config",return_value={"active":True,"model":"lab","rev":"r1"}), \
             patch.object(studio,"report",return_value={"online":True}),patch.object(cloud,"allowed",return_value=True), \
             patch.object(cloud,"SESSION") as session,patch.object(cloud,"management",return_value=("",call)), \
             patch.object(cloud,"read",return_value={"hermes":"fixture"}):
            session.exists.return_value=True
            for change in (dict(lifecycleHolds=["manual"]),dict(lifecycleState="ready"),
                           dict(lifecycleError=None),dict(adapterType="other")):
                call.reset_mock()
                call.return_value={**failed,**change}
                cloud.verify_assistant(None,None)
                call.assert_called_once_with("agents/fixture")
            call.reset_mock()
            call.return_value=failed
            checked=cloud.verify_assistant(None,None)
            cloud.verify_assistant(None,checked)
            self.assertEqual(call.call_count,2)
            call.assert_called_with("agents/fixture/lifecycle/retry",{})
    def test_notebook_is_private_and_not_a_skill_install(self):
        root=knowledge.shelves("codex")["notebook"]
        self.assertTrue(knowledge.allowed("codex",root+"/note.md"))
        for r in ("owner","personal","hermes","dot","grok","archive"):
            self.assertFalse(knowledge.allowed(r,root+"/note.md"))
        with patch.object(knowledge,"Client") as client:
            for action,args in (("notebook_read",dict(id="../dot")),
                                ("notebook_list",dict(page="0")),
                                ("notebook_save",dict(kind="system")),
                                ("notebook_save",dict(kind="skill",title="s",text="x"*16001))):
                with self.assertRaises(studio.Issue):knowledge.notebook("codex",action,args)
            client.return_value.assert_not_called()
    def test_session_report_requires_one_owned_session_and_manual_run(self):
        from unittest.mock import Mock
        c=Mock(user="dot")
        uri=knowledge.shelves("dot")["sessions"]+"/fiction"
        for invalid in [uri+"/history",uri+"/..",uri.replace("dot","grok"),viking.LIBRARY+"/a"]:
            with self.assertRaises(studio.Issue):synthesis.session_report(c,invalid)
        c.assert_not_called()
        c.side_effect=lambda key,*a,**kw:{"compile/configs":{"configs":[]},"fs/stat":{"isDir":True},
            "compile/create":{},"compile":{"status":"pending"}}[key]
        c.ls.return_value={"result":[]}
        self.assertEqual(synthesis.session_report(c,uri)["status"],"notStarted")
        with self.assertRaises(studio.Issue):synthesis.session_report(c,uri,True,"b"*32,False)
        self.assertFalse(any(call.args[0]=="compile" for call in c.call_args_list))
        self.assertEqual(synthesis.session_report(c,uri,True,"b"*32,True)["status"],"pending")
        spec=next(x.args[1] for x in c.call_args_list if x.args[0]=="compile/create")
        self.assertEqual(spec["from"],[uri])
        self.assertTrue(spec["to"].startswith("viking://user/dot/resources/reports/"))
        self.assertEqual(spec["args"],{})
        self.assertTrue(spec["skill"].endswith("/ov-session-report"))

    def test_member_learning_scope(self):
        import team
        with patch.object(studio,"config",return_value={}),patch.object(knowledge,"Client") as client:
            self.assertEqual(knowledge.learning(None,"codex","learning_find",{}),{"enabled":False})
            client.assert_not_called()
        cfg=dict(knowledge={"id":"lab"},learning=list(viking.AGENTS))
        with patch.object(studio,"config",return_value=cfg),patch.object(knowledge,"Client") as client:
            for actor in viking.AGENTS:
                tools={t["name"] for t in team.catalog(actor)}
                self.assertTrue({"learning_read","learning_find","experience_apply","task_outcome"}<=tools)
                for path in ["user/owner/memories/x.md",f"user/{actor}/sessions/a.md",
                             f"user/{actor}/memories/../x.md",f"user/{actor}/skills/%2fxx.md"]:
                    with self.assertRaises(studio.Issue):
                        team.execute(None,actor,"learning_read",dict(uri="viking://"+path))
                with self.assertRaises(studio.Issue):
                    team.execute(None,actor,"task_outcome",dict(reference="test",task="check",result="password=example"))
                with self.assertRaises(studio.Issue):
                    team.execute(None,actor,"experience_apply",dict(reference="test",task="check",uri="viking://resources/x.md"))
            client.return_value.assert_not_called()

    def test_first_use_and_upgrade_scope(self):
        import team_setup
        self.assertEqual(set(team_setup.ROLES),set(viking.AGENTS))
        self.assertFalse(knowledge.allowed("archive","viking://user/owner/skills/knowledge-graph/SKILL.md"))
        with sqlite3.connect(":memory:") as db:
            self.addCleanup(db.close)
            desktop.init(db)
            desktop.init(db)
            self.assertIsNone(archive.device_status(db))
            with self.assertRaises(studio.Issue):archive.authorize(db,True,"")
    def test_no_secrets_in_credential_display(self):
        for kind,spec in cabinet.TYPES.items():
            demo={k.lstrip("*"):"present" for k in spec}
            if kind=="api":demo["auth"]="bearer"
            if kind=="ssh":demo["method"]="password"
            row=cabinet.view("x",dict(values=demo,kind=kind,version=1,name="item",expires=""))
            self.assertTrue(row["filled"])
            self.assertTrue(set(row["filled"]).isdisjoint(row["values"]))
    def test_credential_validation(self):
        for method in cabinet.AUTH:
            v={"auth":method,"endpoint":"https://example.invalid"}
            for k in cabinet.AUTH[method]:
                v[k.lstrip("*")]="value"
            if method=="mtls":
                v.update(certificate="-----BEGIN CERTIFICATE-----",private="-----BEGIN PRIVATE KEY-----\n-----END PRIVATE KEY-----")
            cabinet.check("api",v)
        with self.assertRaises(studio.Issue):cabinet.check("ssh",dict(host="test",method="password",username="user",password="example",port="-8"))
        for endpoint in ("https://x.example.com?q=3","https://a@b.example.com","file:///a","javascript:alert(1)"):
            self.assertFalse(cabinet.valid_url(endpoint))
        with self.assertRaises(studio.Issue):
            cabinet.save(None,"k",dict(kind="api",name="example",values=json.dumps(dict(auth="bearer",model="other",endpoint="https://example.invalid"))),
                         dict(kind="api",values=dict(auth="bearer",endpoint="https://other.invalid",model="prior",secret="fixture")))

if __name__=="__main__":unittest.main()
