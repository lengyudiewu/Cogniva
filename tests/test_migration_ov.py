"""Local-only synthetic fixtures. No viking service, account or vault."""
from pathlib import Path
import io, json, sqlite3, sys, unittest, zipfile
from urllib.error import HTTPError
from urllib.parse import parse_qs
from unittest.mock import patch

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/"ops")]
import migration_ov as m
import knowledge, parcels, viking, studio

def make(spec, scopes=("knowledge", "history", "compiled", "memory"), dense=True):
    meta = dict(format="cogniva-content-1", packages=[], scopes=list(scopes))
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as bundle:
        for uri, files in spec.items():
            name = "ov/" + uri[9:].replace("/", "_") + ".ovpack"
            base = uri.split("/")[-1]
            attrs = {} if not uri.startswith("viking://user/") else {"user_id": uri.split("/")[3]}
            role = attrs.get("user_id", "owner")
            entries = {"":dict(kind="directory", path="", **attrs)}
            records, data = [], bytearray()
            labels = []
            native = io.BytesIO()
            with zipfile.ZipFile(native, "w") as z:
                z.writestr(base + "/files/", "")
                for path, text in files.items():
                    parent = ""
                    for folder in path.split("/")[:-1]:
                        parent = (parent + "/" + folder).strip("/")
                        if parent not in entries:
                            entries[parent] = dict(kind="directory", path=parent, **attrs)
                            z.writestr(base + "/files/" + parent + "/", "")
                    body = text.encode()
                    z.writestr(base + "/files/" + path, body)
                    entries[path] = dict(path=path, kind="file", size=len(body), sha256=m.sha(body), **attrs)
                    if path.endswith(".md") and viking.path_ok(uri + "/" + path, [uri]):
                        labels.append(dict(path=path, sha256=m.sha(body), tags=["origin=cogniva","title=Ferns"]))
                    if not uri.endswith("/sessions"):
                        rec = dict(path=path, record_id=f"r{len(records)+1:06d}", kind="file", level=2, **attrs)
                        if dense:
                            rec["vector"] = dict(dense=dict(offset=len(data)//4,dimensions=2))
                            data.extend(bytes([len(records)+1])*8)
                        records.append(rec)
                if uri==R:
                    records.append(dict(path="",kind="directory",level=0,record_id="root",text="leaked",**attrs))
                lines = b"".join(m.encode(line)+b"\n" for line in records)
                z.writestr(base+"/"+m.RECORDS, lines)
                idx = dict(records=dict(path=m.RECORDS, sha256=m.sha(lines), count=len(records)))
                if data:
                    z.writestr(base+"/"+m.DENSE, data)
                    idx["dense"] = dict(path=m.DENSE, sha256=m.sha(data), count=len(data)//8,dimensions=2,dtype="float32",byte_order="little")
                manifest = dict(format_version=3, kind="openviking.ovpack", root=dict(uri=uri,name=base,
                    scope=uri.split("/")[2], **attrs), entries=list(entries.values()), index=idx,
                    content_sha256=m.digest(entries))
                z.writestr(base+"/"+m.MANIFEST,m.encode(manifest))
            p = dict(uri=uri,file=name,role=role,sha256=manifest["content_sha256"],vectors=dense)
            if uri in knowledge.ROOTS or uri.endswith("/resources/notebook"):
                p["tags"] = name+".tags.jsonl"
                bundle.writestr(p["tags"],b"".join(m.encode(t)+b"\n" for t in labels))
            bundle.writestr(name,native.getvalue())
            meta["packages"].append(p)
        parcels.store(bundle,"manifest.json",meta)
    return zipfile.ZipFile(raw), meta

NOTES = viking.INBOX
LIB = viking.LIBRARY
S = "viking://user/dot/sessions"
N = "viking://user/dot/resources/notebook"
R = "viking://user/personal/resources"
M = "viking://user/archive/memories"
class Model:
    def __init__(self):
        self.files, self.tags, self.acls, self.actions = {}, {}, {}, []
        self.dirs = {NOTES, NOTES+"/dot", LIB, viking.COMPILED, S, M, R}
        self.stop = None
        self.vectors = []
        self.ticket = None

    def request(self, client, route, data=None, headers=None):
        if data is not None:
            assert route == 'resources/temp_upload'
            self.ticket = data.split(b"\r\n\r\n",1)[1].rsplit(b"\r\n--",1)[0]
            return io.BytesIO(b'{"status":"ok","result":{"temp_file_id":"fake"}}')
        assert route.startswith("content/download?")
        return io.BytesIO(self.files[parse_qs(route.split("?",1)[1])["uri"][0]])

    def store(self, uri, data):
        self.files[uri] = data
        for part in range(3,len(uri.split("/"))):
            self.dirs.add("/".join(uri.split("/")[:part]))

    def client(self, role="owner"):
        model = self
        class Client:
            user = role
            def __call__(self, route, data=None, *, uri=None, **kw):
                path = uri or (data or {}).get("root_uri") or (data or {}).get("parent")
                if path:
                    if path.startswith("viking://user/"):
                        assert path.split("/")[3] == role
                    else:
                        assert role == "owner"
                if route == "fs/stat":
                    if uri in model.dirs or uri in model.files:
                        return dict(uri=uri,isDir=uri in model.dirs)
                    raise HTTPError("",404,"",None,None)
                if route == "fs/attrs":
                    return dict(attrs=dict(tags=model.tags.get(uri,[])))
                if route == "acl":
                    if data:
                        model.acls[data["uri"]] = data
                        uri = data["uri"]
                    acl = model.acls.get(uri,viking.PRIVATE)
                    return dict(acl_mode=acl["acl_mode"],direct_entries=acl["entries"],effective_entries=acl["entries"])
                if route == "content/read":
                    return model.files[uri].decode()
                if route == "search/grep":return {"files":[]}
                if route == "search/find":
                    return dict(resources=[dict(uri=u, level=2, tags=model.tags[u]) for u in model.tags
                        if data["query"] in str(model.tags[u]) and knowledge.ORIGIN in model.tags[u]])
                model.actions.append(route)
                if route == "fs/mkdir":
                    model.dirs.add(data["uri"])
                elif route == "content/batch-write":
                    assert data["processing_mode"]=="vectors_only"
                    op, = data["operations"]
                    u = op["uri"]
                    if op["if_absent"]:
                        assert u not in model.files
                    else:
                        assert m.sha(model.files[u]) == op["expected_sha256"]
                        assert model.acls[u] == viking.PRIVATE
                    model.store(u,op["content"].encode())
                    if "acl" in op:
                        model.acls[u] = op["acl"]
                    model.tags[u] = op.get("tags",[])
                    if model.stop == "marker":
                        model.stop=None
                        raise TimeoutError
                    return dict(created=[u] if op["if_absent"] else [],updated=[] if op["if_absent"] else [u],
                                vector_status="complete")
                elif route == "pack/import":
                    assert data["on_conflict"]=="fail" and data["vector_mode"]=="auto"
                    with zipfile.ZipFile(io.BytesIO(model.ticket)) as z:
                        name = z.namelist()[0].strip("/")
                        target = data["parent"] + "/" + name
                        assert target not in model.files and target not in model.dirs
                        report = json.loads(z.read(name + "/" + m.MANIFEST))
                        assert report["root"]["uri"] == target
                        ent = {e["path"]:e for e in report["entries"]}
                        assert m.digest(ent) == report["content_sha256"]
                        if report["index"].get("dense"):
                            vec = z.read(name+"/"+m.DENSE)
                            model.vectors.append(vec)
                            assert m.sha(vec) == report["index"]["dense"]["sha256"]
                            lines = list(map(json.loads,z.read(name+"/"+m.RECORDS).splitlines()))
                            assert [x["vector"]["dense"]["offset"] for x in lines] == list(range(0,len(vec)//4,2))
                        for p,e in ent.items():
                            u = target + ("/"+p if p else "")
                            if e["kind"] == "directory":
                                model.dirs.add(u)
                            else:
                                body = z.read(name+"/files"+("/"+p if p else ""))
                                assert m.sha(body) == e["sha256"] and u not in model.files
                                model.store(u,body)
                                if model.stop=="branch":
                                    model.stop=None
                                    raise TimeoutError
                        return dict(uri=target)
                else:
                    raise AssertionError(route)

            def raw(self, route, **kw):
                return dict(result=self(route, **kw))

            def ls(self, uri, **kw):
                return dict(result=[dict(uri=k,tags=t) for k,t in model.tags.items() if k.startswith(uri+"/")
                                   and set(kw.get("tags") or [])<=set(t)],has_more=False)
        return Client()

class Tests(unittest.TestCase):
    def setUp(self):
        self.model = Model()
        self.client = self.enterContext(patch.object(viking,"Client",side_effect=self.model.client))
        self.enterContext(patch.object(m,"request",side_effect=self.model.request))
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        knowledge.bookmarks(self.db)

    def run_ov(self, pair, scopes=None, apply=False):
        z,meta = pair
        self.addCleanup(z.close)
        result = m.run(self.db,z,meta,scopes or meta["scopes"],apply=apply)
        json.dumps(result)
        return result

    def test_docs(self):
        pair = make({NOTES:{"dot/收回.md":"secret"},LIB:{"a.md":"A","b.md":"B"},N:{"note.md":"note"}})
        self.model.store(LIB+"/b.md",b"local")
        preview=self.run_ov(pair)
        self.assertEqual(self.model.actions,[])
        self.assertEqual(preview,dict(added=3,skipped=0,conflicts=1,items=["b.md"],warnings=[]))
        self.assertEqual(preview,self.run_ov(pair,apply=True))
        self.assertEqual(self.model.files[LIB+"/b.md"],b"local")
        self.assertEqual(self.model.acls[NOTES+"/dot/收回.md"],viking.PRIVATE)
        actions=list(self.model.actions)
        self.assertEqual(self.run_ov(pair,apply=True)["skipped"],3)
        self.assertEqual(self.model.actions,actions)
        self.model.tags[LIB+"/a.md"]=["title=local"]
        self.assertEqual(self.run_ov(pair,apply=True)["conflicts"],2)
        self.assertEqual(self.model.actions,actions)

    def test_lost_marker(self):
        pair = make({NOTES:{"dot/a.md":"original"}})
        self.model.stop="marker"
        with self.assertRaisesRegex(studio.Issue,"api.operation_failed"):
            self.run_ov(pair,apply=True)
        self.assertNotIn(b"original",self.model.files[NOTES+"/dot/a.md"])
        self.assertEqual(self.run_ov(pair,apply=True)["added"],1)
        self.assertEqual(self.model.files[NOTES+"/dot/a.md"],b"original")

    def test_skills_visible(self):
        source="---\nname: fern-sample\ndescription: Count leaves\n---\n\nTest"
        pair=make({knowledge.SKILLS:{"fern-sample/SKILL.md":source,"fern-sample/.abstract.md":"abstract",
                   ".skill-history/fern-sample.json":"old"}, "viking://user/dot/skills":{"private/SKILL.md":"dot"}})
        self.assertEqual(self.run_ov(pair,apply=True)["added"],2)
        self.assertEqual(self.run_ov(pair,apply=True)["skipped"],2)
        owner=self.model.client()
        for query in ("","fern-sample"):
            item, = knowledge.listing(self.db, owner, "owner", dict(shelf="library",query=query))["items"]
            self.assertIn("fern-sample",item["title"])
            self.assertTrue(knowledge.allowed("owner",item["uri"]))
            detail=knowledge.detail(self.db,owner,"owner",item["uri"])
            self.assertEqual(detail["content"],source)
            self.assertFalse(detail["shared"])
        self.assertFalse(any(p.startswith(knowledge.SKILLS+"/") for p in self.model.files))

    def test_skill_sources_attachments_and_reexport(self):
        pair=make({knowledge.SKILLS:{"fern-sample/SKILL.md":"team",
                   "fern-sample/refs/near/info.md":"one","fern-sample/refs/far/info.md":"two"},
                   "viking://user/owner/skills":{"fern-sample/SKILL.md":"owner"}})
        self.assertEqual(self.run_ov(pair,apply=True)["added"],4)
        self.assertEqual(self.run_ov(pair,apply=True)["skipped"],4)
        self.assertEqual(self.model.files[m.RECOVERED+"/team-fern-sample.md"],b"team")
        self.assertEqual(self.model.files[m.RECOVERED+"/owner-fern-sample.md"],b"owner")
        c=self.model.client()
        def limited(root,**kw):
            rows=[dict(uri=k,tags=t) for k,t in self.model.tags.items()
                  if k.startswith(root+"/") and k[len(root)+1:].count("/")<3]
            return dict(result=rows,has_more=False)
        c.ls=limited
        for view in ("library","all"):
            rows=knowledge.listing(self.db,c,"owner",dict(shelf=view))["items"]
            self.assertEqual(len(rows),4)
            self.assertEqual(len({r["title"] for r in rows}),4)
            self.assertTrue(any("refs/far/info.md" in r["title"] for r in rows))
        report=dict(entries=[dict(kind="file",path=u[len(LIB)+1:],sha256=m.sha(body))
                        for u,body in self.model.files.items()])
        with zipfile.ZipFile(io.BytesIO(),"w") as out:
            name=parcels.document_tags(out,c,LIB,report,"skills")
            labels=list(map(json.loads,out.read(name).splitlines()))
        self.assertEqual(len(labels),4)
        for label in labels:
            self.assertEqual(self.model.tags[LIB+"/"+label["path"]],label["tags"])

    def test_old_deep_backup(self):
        from unittest.mock import Mock
        c=Mock()
        paths=["Conflict.md","Fern.md","recovered-skills/team/fern-sample/SKILL.md"]
        files=dict(entries=[dict(kind="file",path=k,sha256=m.sha(k.encode())) for k in paths])
        rows=[dict(uri=LIB+"/"+k,isDir=False,tags=["origin=cogniva","title="+k]) for k in paths]
        c.raw.side_effect=[dict(result=rows[:2],has_more=True),dict(result=rows[2:],has_more=False)]
        with zipfile.ZipFile(io.BytesIO(),"w") as out:
            key=parcels.document_tags(out,c,LIB,files,"library")
            labels=list(map(json.loads,out.read(key).splitlines()))
            self.assertEqual([item["path"] for item in labels],paths)
            self.assertEqual(labels[-1]["tags"],rows[-1]["tags"])
        c.ls.assert_not_called()
        for call,offset in zip(c.raw.call_args_list,[0,2],strict=True):
            self.assertEqual(call.args,("fs/tree",))
            self.assertEqual(call.kwargs,dict(uri=LIB,output="original",include_tags="true",
                             offset=offset,limit=250,level_limit=4))
        c.raw.side_effect=[dict(result=rows[:2],has_more=False)]
        with zipfile.ZipFile(io.BytesIO(),"w") as out:
            with self.assertRaisesRegex(studio.Issue,"api.backup_changed"):
                parcels.document_tags(out,c,LIB,files,"partial")

    def test_partial_session(self):
        pair=make({S:{"s1/.meta.json":"{}","s1/messages.jsonl":"test","s2/messages.jsonl":"more"}})
        self.model.stop="branch"
        with self.assertRaises(studio.Issue):
            self.run_ov(pair, apply=True)
        self.assertEqual(self.run_ov(pair)["skipped"],1)
        self.assertEqual(self.run_ov(pair,apply=True)["added"],2)
        self.assertEqual(self.run_ov(pair,apply=True)["skipped"],3)

    def test_scope_and_vectors(self):
        pair=make({R:{"archive/file.txt":"history","reports/job/a.md":"report"},
                   M:{"personal/doc.md":"private"},viking.COMPILED:{"wiki/file.md":"wiki"}})
        self.assertEqual(self.run_ov(pair,["compiled"],True)["added"],2)
        self.assertEqual(self.model.vectors[0],b"\x02"*8)
        self.assertNotIn(R+"/archive/file.txt",self.model.files)
        self.assertEqual(self.run_ov(pair,["history"],True)["added"],1)
        self.assertEqual(self.run_ov(pair,["memory"],True)["added"],1)
        self.assertEqual(self.run_ov(pair,apply=True)["skipped"],4)

    def test_registered_and_changed_skills(self):
        source=knowledge.SKILLS
        pair=make({source:{"a/SKILL.md":"new","b/SKILL.md":"same"}})
        self.model.store(source+"/a/SKILL.md",b"local")
        self.model.store(source+"/b/SKILL.md",b"same")
        result=self.run_ov(pair,apply=True)
        self.assertEqual((result["skipped"],result["conflicts"],result["added"]),(1,1,0))
        self.assertEqual(self.model.actions,[])

    def test_existing_compilation(self):
        root=viking.COMPILED+"/graph"
        self.model.store(root+"/old.txt",b"local")
        pair=make({viking.COMPILED:{"graph/old.txt":"incoming","graph/edges.txt":"edges"}})
        result=self.run_ov(pair,apply=True)
        self.assertEqual((result["conflicts"],result["added"]),(1,1))
        self.assertEqual(self.model.actions,["content/batch-write"])
        self.assertEqual(self.model.files[root+"/old.txt"],b"local")
        self.assertEqual(self.run_ov(pair,apply=True)["added"],0)

    def test_scoped_reports(self):
        self.model.dirs.remove(R)
        pair=make({R:{"a.txt":"history","reports/b.md":"report",".abstract.md":"history summary"}})
        self.run_ov(pair,["compiled"],True)
        self.assertEqual(self.model.files,{R+"/reports/b.md":b"report"})
        with zipfile.ZipFile(io.BytesIO(self.model.ticket)) as z:
            self.assertNotIn(b"leaked",z.read("resources/"+m.RECORDS))

    def test_index_and_tags_integrity(self):
        for suffix in ["tags","vectors","content","index"]:
            with self.subTest(suffix=suffix):
                z,meta=make({LIB:{"a.md":"xyz"}})
                raw=io.BytesIO()
                name=meta["packages"][0]["file"]
                with z, zipfile.ZipFile(raw,"w") as out:
                    for n in z.namelist():
                        data=z.read(n)
                        if n==name:
                            b=io.BytesIO()
                            with zipfile.ZipFile(io.BytesIO(data)) as pack, zipfile.ZipFile(b,"w") as native:
                                for k in pack.namelist():
                                    blob=pack.read(k)
                                    part={"vectors":m.DENSE,"content":"files/a.md","index":m.RECORDS}.get(suffix)
                                    if part and k.endswith(part):
                                        blob=bytes([blob[0]^1])+blob[1:]
                                    native.writestr(k,blob)
                            data=b.getvalue()
                        if suffix=="tags" and n==name+".tags.jsonl":
                            data=data.replace(b"title=Ferns",b"acl=public")
                        out.writestr(n,data)
                with self.assertRaisesRegex(studio.Issue,"api.backup_corrupt"):
                    self.run_ov((zipfile.ZipFile(raw),meta),apply=True)
                self.assertFalse(self.model.actions)

    def test_identities(self):
        for role in viking.READERS:
            home=f"viking://user/{role}/"
            self.assertIn(home+"sessions",m.roots(role))
            self.assertEqual(home+"resources" in m.roots(role),role not in viking.AGENTS)
            self.assertEqual(home+"resources/reports" in m.roots(role),role!="owner")
            self.assertEqual(home+"resources/notebook" in m.roots(role),role in viking.AGENTS)
            pair=make({home+"peers":{"guest/memories/test/a.md":"abc"},
                       home+"memories":{"entities/test.md":"one"},
                       home+"sessions":{"s0/messages.jsonl":"two"}})
            self.assertEqual(self.run_ov(pair,apply=True)["added"],3)
            self.assertEqual(self.run_ov(pair,apply=True)["skipped"],3)
        self.assertEqual(self.client.call_count,16)

    def test_invalid(self):
        for mode in ("path","role","hash","tags","root"):
            pair=make({LIB:{"../a.md" if mode=="path" else "a.md":"a"}})
            p=pair[1]["packages"][0]
            if mode=="role":p["role"]="dot"
            if mode=="hash":p["sha256"]="0"*64
            if mode=="tags":p.pop("tags")
            if mode=="root":p["uri"]=NOTES
            with self.assertRaisesRegex(studio.Issue,"api.backup_corrupt"):
                self.run_ov(pair,apply=True)
            self.assertFalse(self.model.actions)

    def test_no_ov(self):
        pair=make({LIB:{"a.md":"a"}},scopes=["knowledge","settings"])
        self.assertEqual(self.run_ov(pair,["settings"])["added"],0)
        self.client.assert_not_called()

    def test_route_and_local(self):
        from types import SimpleNamespace
        import migration, migration_local
        z,_=make({knowledge.SKILLS:{"fern-sample/SKILL.md":"example"},
                  NOTES:{"dot/a.md":"private"}, LIB:{"a.md":"conflict"}})
        self.addCleanup(z.close)
        raw=z.fp
        raw.stat=lambda:SimpleNamespace(st_size=len(raw.getvalue()))
        self.model.store(LIB+"/a.md",b"local")
        item=dict(path=raw,kind="content",size=raw.stat().st_size,meta=migration.inspect_content(raw))
        d=dict(scopes="knowledge,memory")
        changes=self.db.total_changes
        preview=migration.run(self.db,item,d,False)
        self.assertEqual(self.db.total_changes,changes)
        self.assertEqual(self.model.actions,[])
        self.assertEqual(preview,dict(added=2,skipped=0,conflicts=1,items=["a.md"],
                         warnings=["api.migration_private_skills"]))
        self.assertEqual(migration.run(self.db,item,d,True),preview)
        self.assertEqual(migration.run(self.db,item,d,True),dict(preview,added=0,skipped=2))
        self.assertEqual(self.model.files[LIB+"/a.md"],b"local")

    def export(self, scopes, files):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import Mock
        class Source:
            user="personal"
            key="test"
            def ls(self,uri,**params):
                if uri not in [R,R+"/reports"]:
                    return {"result":[]}
                prefix=uri[len(R)+1:]
                names=sorted({k.split("/")[0] for k in files if not k.startswith(".")})
                if prefix:
                    names=[k.split("/",1)[1] for k in files if k.startswith(prefix+"/")]
                # One result per page to exercise continuation after reports.
                pos=params.get("offset",0)
                return dict(result=[dict(uri=uri+"/"+k,isDir=k not in files) for k in names[pos:pos+1]],
                            has_more=len(names)>pos+1)
        calls=[]
        def fetch(req,timeout):
            uri=json.loads(req.data)["uri"]
            calls.append(uri)
            prefix=uri[len(R):].lstrip("/")
            if prefix:prefix+="/"
            z,meta=make({uri:{k[len(prefix):]:text for k,text in files.items() if k.startswith(prefix)}})
            with z:return io.BytesIO(z.read(meta["packages"][0]["file"]))
        folder=Path(self.enterContext(TemporaryDirectory()))
        path=folder/"backup.zip"
        local=SimpleNamespace(include_receipts=lambda db,status:status)
        with patch.object(parcels,"location",return_value=path), patch.object(parcels,"sources"), \
             patch.object(parcels.os,"fchmod",create=True),patch.object(parcels.archive,"ROOT",folder), \
             patch.object(viking,"READERS",("personal",)),patch.object(viking,"Client",return_value=Source()), \
             patch.object(parcels,"build_opener",return_value=SimpleNamespace(open=fetch)), \
             patch.object(parcels.synthesis,"status",return_value={}),patch.dict(sys.modules,migration_local=local):
            parcels.build(Mock(),"test",scopes)
        bundle=self.enterContext(zipfile.ZipFile(path))
        return calls, (bundle,json.loads(bundle.read("manifest.json")))

    def test_export_reports_only(self):
        calls, pair=self.export(["history"],{"reports/a.md":"report"})
        self.assertEqual(calls,[])
        self.assertEqual(pair[1]["packages"],[])
        self.assertEqual(pair[0].namelist(),["manifest.json"])

    def test_export_directories(self):
        calls,pair=self.export(["history"],{"reports/a.md":"report","work/one.md":"one","archive/a.md":"a"})
        self.assertEqual(calls,[R+"/archive",R+"/work"])
        self.assertEqual(self.run_ov(pair,apply=True)["added"],2)
        self.assertEqual(self.model.files,{R+"/archive/a.md":b"a",R+"/work/one.md":b"one"})

    def test_export_loose_files(self):
        calls,pair=self.export(["history"],{"reports/a.md":"report","files/t.md":"t","a.md":"one",
                                           ".abstract.md":"leaked",".overview.md":"leaked"})
        self.assertEqual(calls,[R])
        z,meta=pair
        with zipfile.ZipFile(io.BytesIO(z.read(meta["packages"][0]["file"]))) as native:
            for name in native.namelist():
                self.assertNotIn("reports",name)
                self.assertNotIn(b"leaked",native.read(name))
                self.assertNotIn(b"report",native.read(name))
            self.assertEqual(native.read("resources/"+m.DENSE),b"\x02"*8+b"\x03"*8)
        self.assertEqual(self.run_ov(pair,apply=True)["added"],2)
        self.assertEqual(self.model.files,{R+"/files/t.md":b"t",R+"/a.md":b"one"})

    def test_export_combined(self):
        files={"reports/a.md":"report","archive/a.md":"history"}
        calls,pair=self.export(["history","compiled"],files)
        self.assertEqual(calls,[R])
        self.run_ov(pair,["history"],True)
        self.assertEqual(self.model.files,{R+"/archive/a.md":b"history"})
        self.run_ov(pair,["compiled"],True)
        self.assertEqual(self.model.files[R+"/reports/a.md"],b"report")
        self.assertEqual(self.run_ov(pair,apply=True)["skipped"],2)
        calls,compiled=self.export(["compiled"],files)
        self.assertEqual(calls,[R+"/reports"])
        self.assertEqual(self.run_ov(compiled,apply=True)["skipped"],1)

    def test_cap(self):
        files={f"{n}.md":"data" for n in range(30)}
        for name in files:
            self.model.store(LIB+"/"+name,b"local")
        result=self.run_ov(make({LIB:files},dense=False),apply=True)
        self.assertEqual((result["conflicts"],len(result["items"]),result["warnings"]),(30,20,["api.backup_vectors"]))

if __name__ == "__main__":
    unittest.main()
