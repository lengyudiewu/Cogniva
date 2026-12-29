"""Private workspace data in cogniva-content-1."""
from contextlib import closing, contextmanager
import hashlib
from itertools import groupby
import json
import os
import shutil
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tempfile
import time
from zipfile import BadZipFile
from zoneinfo import available_timezones

import archive, ingest, knowledge, meter, portal, studio, synthesis, viking
from studio import ensure

CORRUPT="api.backup_corrupt"
MISSING=object()

def valid(ok):
    ensure(ok,CORRUPT)

def exists(db,name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone()

class Result(dict):
    def __init__(self,apply):
        super().__init__(added=0,skipped=0,conflicts=0,items=[],warnings=[])
        self.apply=apply

    def accept(self,name,old,new):
        if old is MISSING:
            self["added"]+=1
            return self.apply
        if old==new:self["skipped"]+=1
        else:
            self["conflicts"]+=1
            if len(self["items"])<20:self["items"].append(name[:80])
        return False

def conversations(db,bundle,out):
    options=exists(db,"chat_options")
    last=""
    with bundle.open("workspace/conversations.jsonl") as stream:
        for cid,rows in groupby(map(json.loads,stream),lambda r:r["id"]):
            valid(re.fullmatch("[a-zA-Z0-9_-]{1,100}",cid) and cid>last)
            last=cid
            messages=[]
            previous=0
            head=None
            for r in rows:
                fields=tuple(r[k] for k in ("title","folder","pin","archived","created","persona"))
                valid(head is None or head==fields)
                head=fields
                title,folder,pin,archived,created,persona=head
                valid(persona in viking.PROFILES and pin in (0,1) and type(archived)==type(created)==int
                      and isinstance(title,str) and isinstance(folder,str))
                if r["turn"] is None:
                    valid(previous==0 and r["question"] is r["answer"] is r["ts"] is None)
                    previous=-1
                else:
                    valid(0<=previous<r["turn"] and type(r["ts"])==int and
                          all(isinstance(r[k],str) for k in ("question","answer")))
                    messages.append((r["question"],r["answer"],r["ts"]))
                    previous=r["turn"]
                valid(not any(archive.SENSITIVE.search(v) for v in r.values() if isinstance(v,str)))
            local=db.execute("SELECT title,folder,pin,archived,created FROM chats WHERE id=?",(cid,)).fetchone()
            old=MISSING
            if local:
                opt=options and db.execute("SELECT persona FROM chat_options WHERE chat=?",(cid,)).fetchone()
                turns=db.execute("SELECT question,answer,ts FROM turns WHERE chat=? ORDER BY id",(cid,))
                old=(tuple(local)+(opt[0] if opt else "personal",),list(map(tuple,turns)))
            if not out.accept(title or cid,old,(head,messages)):continue
            if not options:
                db.execute("CREATE TABLE IF NOT EXISTS chat_options(chat TEXT PRIMARY KEY,persona TEXT NOT NULL,choice TEXT NOT NULL)")
                options=True
            if folder:db.execute("INSERT OR IGNORE INTO folders VALUES(?)",(folder,))
            updated=max(created,messages[-1][2]) if messages else created
            db.execute("INSERT INTO chats(id,title,folder,pin,archived,created,updated,session) VALUES(?,?,?,?,?,?,?, '')",
                       (cid,*head[:5],updated))
            db.execute("INSERT INTO chat_options VALUES(?,?,'{}')",(cid,persona))
            db.executemany("INSERT INTO turns(chat,question,answer,ts) VALUES(?,?,?,?)",((cid,*m) for m in messages))

def preference(db,key):
    if exists(db,"portal"):
        row=db.execute("SELECT data FROM portal WHERE key=?",(key,)).fetchone()
        if row:return json.loads(row[0])
    return MISSING

def remember(db,out,key,data):
    if out.accept(key,preference(db,key),data):meter.save(db,key,data)

def include_hints(db,public):
    previous=preference(db,"migration/members")
    if previous is MISSING:return
    for member in previous["members"]:
        if member not in public["members"]:public["members"].append(member)
    for role,model in previous["models"].items():
        public["models"].setdefault(role,model)

def include_receipts(db,status):
    for job,info in status["jobs"].items():
        previous=preference(db,"migration/compile/"+job)
        if previous is MISSING:continue
        current={run["id"] for run in info["runs"]}
        info["runs"].extend(r for r in previous["runs"] if r["id"] not in current)
    return status

def summary(db):
    hints=preference(db,"migration/members")
    if hints is MISSING:hints={"members":[],"models":{}}
    compiled=[]
    for job in synthesis.JOBS:
        info=preference(db,"migration/compile/"+job)
        if info is not MISSING:compiled.append(dict(job=job,count=len(info["runs"])))
    return dict(members=hints["members"],models=[dict(role=k,id=m["id"]) for k,m in hints["models"].items()],
                compiled=compiled)

def bookmark_labels(db,prefs,out):
    # Local tags win if an opaque path already points at different content.
    # Read under the bookmark's own identity and before opening a write transaction.
    labels={}
    clients={}
    for star in prefs.get("saved",[]):
        role,uri,ts=star["role"],star["uri"],star["ts"]
        valid(knowledge.allowed(role,uri) and "/sessions/" not in uri and type(ts)==int)
        if not out.apply:continue
        if exists(db,"library_stars") and db.execute(
                "SELECT 1 FROM library_stars WHERE role=? AND uri=?",(role,uri)).fetchone():continue
        try:
            if role not in clients:clients[role]=viking.Client(role)
            c=clients[role]
            item=c("fs/stat",uri=uri)
            if not item or item.get("isDir"):raise ValueError()
            if viking.path_ok(uri,knowledge.ROOTS) or role in viking.AGENTS:
                item["tags"]=(c("fs/attrs",uri=uri).get("attrs") or {}).get("tags",[])
            meta=knowledge.record(dict(item,uri=uri),role)
            labels[role,uri]=(meta["title"],meta["kind"],meta["author"])
        except (OSError,RuntimeError,studio.Issue,ValueError,KeyError,AttributeError,TypeError):
            # Offline and old settings-only packages retain the reference. The
            # cached title is a search hint, never evidence of access or authorship.
            title=star.get("label")
            labels[role,uri]=(title if isinstance(title,str) and len(title)<=1024 else None,None,None)
            if "api.migration_unlinked" not in out["warnings"]:out["warnings"].append("api.migration_unlinked")
    return labels

def settings(db,prefs,out,*,writing=lambda:None):
    labels=bookmark_labels(db,prefs,out)
    if out.apply and not db.in_transaction:db.execute("BEGIN IMMEDIATE")
    # Validate with the native setters in a throwaway database, including during preview.
    with closing(sqlite3.connect(":memory:")) as check:
        if prefs.get("prices"):
            prices=meter.change_prices(check,{"value":json.dumps(prefs["prices"])})
            remember(db,out,"prices",prices)
        if prefs.get("portal"):
            form={"value":json.dumps(prefs["portal"])}
            portal.update(check,form)
            home=portal.update(check,dict(form,scope="seats"))
            remember(db,out,"home",home)
    activate=False
    zone=prefs.get("zone")
    if zone:
        valid(re.fullmatch(r"[\w+.-]+(?:/[\w+.-]+)*",zone) and ".." not in zone)
        zones=available_timezones()
        valid(not zones or zone in zones-{"Factory","localtime"})
        old=db.execute("SELECT zone FROM owner").fetchone()[0]
        if out.accept("zone",old or MISSING,zone):
            db.execute("UPDATE owner SET zone=?",(zone,))
            activate=True
    cfg=studio.config(db)
    profile_changed=False
    for key,limit in (("workName",28),("workStyle",1600),("workAvatar",239999),("name",28),("avatar",239999),("call",50),("style",1600)):
        work=key.startswith("work")
        value=(prefs if work else prefs.get("profile",{})).get(key)
        if not value:continue
        valid(isinstance(value,str) and len(value)<=limit and not archive.SENSITIVE.search(value))
        if key.lower().endswith("avatar"):
            try:studio.validate_avatar(value)
            except studio.Issue:raise studio.Issue(CORRUPT) from None
        target=cfg if work else cfg.setdefault("profile",{})
        if out.accept(key,target.get(key) or MISSING,value):
            if key in ("workAvatar","avatar") and target.get(key)!=value:
                import resources
                resources.bind(db,"workbench" if work else "personal",None)
            target[key]=value
            profile_changed=True
            if key in ("workName","workStyle","name","call","style"):activate=True
    # Retain unbound names and model hints as owner-only data. A live agent ID,
    # recall consent or an operational route cannot be inferred from a label.
    members=[{k:m[k] for k in ("provider","name")} for m in prefs.get("members",[])]
    models={role:{k:m[k] for k in ("provider","native","id") if k in m}
            for role,m in prefs.get("models",{}).items()}
    for m in members:valid(m["provider"] in ("dot","grok","codex"))
    members=[dict(name=n,provider=p) for p,n in dict.fromkeys((m["provider"],m["name"]) for m in members)]
    for item in [*members,*models.values()]:
        for value in item.values():
            valid(isinstance(value,str) and len(value)<=512 and "://" not in value and not archive.SENSITIVE.search(value))
    previous=preference(db,"migration/members")
    if previous is MISSING:previous=dict(members=[],models={})
    connected=[dict(provider=k.partition(":")[0],name=n) for k,n in db.execute("SELECT kind,name FROM external_members")]
    changed=False
    for member in members:
        old=member if member in previous["members"] or member in connected else MISSING
        if out.accept("member/"+member["name"],old,member):
            previous["members"].append(member)
            changed=True
    for role,model in models.items():
        valid(role in ("main",*studio.roles) and model.get("id"))
        live=cfg.get("model") if role=="main" else cfg.get("routes",{}).get(role)
        old=previous["models"].get(role,MISSING)
        if live:old={k:live[k] for k in ("provider","native","id") if k in live}
        if out.accept("model/"+role,old,model):
            previous["models"][role]=model
            changed=True
    if changed:meter.save(db,"migration/members",previous)
    for star in prefs.get("saved",[]):
        role,uri,ts=star["role"],star["uri"],star["ts"]
        row=exists(db,"library_stars") and db.execute("SELECT ts FROM library_stars WHERE role=? AND uri=?",(role,uri)).fetchone()
        old=row[0] if row else MISSING
        if out.apply and not row and (role,uri) not in labels:
            old=None  # unstarred locally while resolving other labels
        if out.accept("star/"+uri.split("/")[-1],old,ts):
            knowledge.bookmarks(db)
            db.execute("INSERT INTO library_stars(role,uri,ts,label,category,author) VALUES(?,?,?,?,?,?)",
                       (role,uri,ts,*labels[role,uri]))
    if activate and cfg.get("active"):
        if "profile" in cfg:
            for field in ("call","style","avatar"):cfg["profile"].setdefault(field,"")
        try:
            studio.activate(db,cfg)
        except studio.Issue as exc:
            # The native runtime receipt is committed before publication.
            if exc.args==("api.runtime_pending",):writing()
            raise
        writing()
        return
    if profile_changed:studio.save(db,cfg)
    # The pending configuration survives the upload. Publish the latest committed state.
    if out.apply and cfg.pending_runtime:
        writing()
        try:
            studio.reconcile(db)
        except OSError:
            raise studio.Issue("api.runtime_pending") from None

def compiled(db,data,out):
    # The snapshot contains receipts, not executable compile configs or triggers.
    for job,info in data["jobs"].items():
        valid(job in synthesis.JOBS and type(info["auto"])==bool and isinstance(info["runs"],list))
        key="migration/compile/"+job
        local=preference(db,key)
        if local is MISSING:local=dict(auto=info["auto"],next=info.get("next"),runs=[])
        known={r["id"]:r for r in local["runs"]}
        changed=False
        for run in info["runs"]:
            valid(isinstance(run["id"],str) and isinstance(run["status"],str))
            receipt={k:run[k] for k in ("id","status","time","end","mode","counts") if k in run}
            if out.accept(job+"/"+run["id"],known.get(run["id"],MISSING),receipt):
                local["runs"].append(receipt)
                changed=True
            known.setdefault(run["id"],receipt)
        if changed:meter.save(db,key,local)


def cursors(bundle):
    name="state/ingest.sqlite"
    if name not in bundle.namelist():return {}
    valid(bundle.getinfo(name).file_size<=128*1024*1024)
    with closing(sqlite3.connect(":memory:")) as src:
        data=bundle.read(name)
        # Native SQLite backup is self-contained, but retains the WAL flag.
        # In-memory SQLite has no WAL sidecar (file format bytes 18 and 19).
        if data[18:20]==b"\x02\x02":data=data[:18]+b"\x01\x01"+data[20:]
        src.deserialize(data)
        src.execute("PRAGMA trusted_schema=OFF")
        src.execute("PRAGMA query_only=ON")
        valid(src.execute("SELECT name,type FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()==[("ingest_cursor","table")])
        valid(src.execute("PRAGMA quick_check").fetchall()==[("ok",)])
        rows={}
        for row in src.execute("SELECT "+ingest.COLUMNS+" FROM ingest_cursor"):
            harness,key,session,kind,value,locator=row[:6]
            valid(harness=="codex" and kind=="byte_offset" and session not in (".","..") and re.fullmatch(r"[\w.-]+",session or ""))
            sid=PurePosixPath(locator).stem.removeprefix("rollout-")
            valid(archive.ID.fullmatch(sid) and sid not in rows)
            # OV 0.5.10 appends the fork UUID to session_meta.id on forked logs.
            valid(key==sid or ("_" in sid and key==sid+"_"+sid.split("_")[1]))
            valid(locator=="/feed/"+archive.path(sid).relative_to(archive.FEED).as_posix())
            valid(all(type(row[i])==int and row[i]>=0 for i in (7,8,9,11,12)) and row[9] in (0,1))
            valid(bool(row[10])==bool(row[11]) and isinstance(value,str) and value)
            valid(all(v is None or isinstance(v,(int,str)) for v in row))
            offsets(row)
            rows[sid]=row
        return rows

def offsets(row):
    points={0}
    if row:
        for raw in (row[4],row[10]):
            if raw:
                offset=json.loads(raw)["offset"]
                valid(type(offset)==int and offset>=0)
                points.add(offset)
    return points

def verify_stream(stream,sid,row):
    # Files are appended by archive.accept. Validate the exact message-only wire
    # format, including index continuity, before exposing a file to native ingest.
    digest=hashlib.sha256()
    boundaries=offsets(row)
    size=0
    for index,line in enumerate(iter(lambda:stream.readline(archive.MAX_LINE),b"")):
        valid(len(line)<archive.MAX_LINE)
        if index==0:
            valid(json.loads(line)==dict(type="session_meta",payload=dict(id=sid),index=0) and line.endswith(b"\n"))
        else:
            msg=json.loads(line)
            body=msg["payload"]
            item=dict(role=body["role"],text=body["content"][0]["text"],timestamp=msg.get("timestamp"))
            expected=archive.encode(sid,index-1,[item])
            if index==1:expected=expected.partition(b"\n")[2]
            valid(line==expected)
        size+=len(line)
        boundaries.discard(size)
        digest.update(line)
    valid(size and boundaries=={0})
    return digest.hexdigest()

def send_cursors(rows):
    request=archive.FEED/"restore.json"
    ensure(not request.exists(),"api.backup_cursor")
    with tempfile.TemporaryDirectory(dir=archive.FEED) as folder:
        tmp=Path(folder)/"request"
        with tmp.open("x") as stream:json.dump(rows,stream)
        tmp.replace(request)
    try:
        for _ in range(80):
            if not request.exists():
                index=json.loads((archive.FEED/"paused.json").read_bytes())
                ensure(all(index.get(r[1])==ingest.fingerprint(r) for r in rows),"api.backup_cursor")
                return
            time.sleep(.25)
        raise studio.Issue("api.backup_cursor")
    finally:request.unlink(missing_ok=True)

def check_ready(bundle,scopes,meta=None):
    """May also run before OV writes, including when applying a prior preview."""
    if "history" not in scopes:return
    native=any(isinstance(p,dict) and p.get("uri")==archive.SESSIONS_URI for p in (meta or {}).get("packages",[]))
    if native or any(n.startswith("feed/") for n in bundle.namelist()):
        ensure(not archive.ACTIVE.exists() and (archive.FEED/"paused.json").is_file(),
               "api.migration_pause_feed")

@contextmanager
def validated():
    try:yield
    except (KeyError,IndexError,AttributeError,ValueError,TypeError,OverflowError,RecursionError,sqlite3.DatabaseError,BadZipFile):
        raise studio.Issue(CORRUPT) from None

def prepare_sources(bundle,meta,scopes):
    with validated():
        return inspect_sources(bundle,meta,scopes)

def inspect_sources(bundle,meta,scopes):
    # Keep just the identities and digests. OV can now mark an entire group
    # conflicted before any missing branch or local cursor is published.
    check_ready(bundle,scopes,meta)
    groups={}
    planned=[]
    warnings=[]
    if "history" not in scopes:
        if "compiled" in scopes and "history" not in meta["scopes"] and "state/ingest.sqlite" in bundle.namelist():
            warnings.append("api.migration_unmatched_cursor")
        return groups,planned,warnings
    files={}
    for name in bundle.namelist():
        if not name.startswith("feed/"):continue
        sid=PurePosixPath(name).stem.removeprefix("rollout-")
        valid(archive.ID.fullmatch(sid) and sid not in files)
        valid(name=="feed/"+archive.path(sid).relative_to(archive.FEED).as_posix())
        files[sid]=name
    valid(len(files)==meta.get("sessions",len(files)))
    rows=cursors(bundle)
    if rows.keys()-files.keys():warnings.append("api.migration_unmatched_cursor")
    if not files:return groups,planned,warnings
    if not rows and not meta.get("checkpoint"):warnings.append("api.migration_no_cursor")
    with archive.LOCK:
        check_ready(bundle,scopes)
        local=json.loads((archive.FEED/"paused.json").read_bytes())
        for sid,name in files.items():
            path=archive.path(sid)
            valid(path.resolve()==path)
            row=rows.get(sid)
            with bundle.open(name) as stream:digest=verify_stream(stream,sid,row)
            old=MISSING
            if path.exists():
                with path.open("rb") as stream:old=hashlib.file_digest(stream,"sha256").hexdigest()
            if row:
                # Only transfer byte boundaries verified against the packaged log.
                # Keep an identical native row intact, including its rotation guard.
                row=ingest.portable_cursor(row)
                if row[1] in local:
                    if old==digest:
                        native=ingest.portable_cursor(row,path.stat().st_ino)
                        if local[row[1]]==ingest.fingerprint(native):row=native
                    elif old is MISSING and local[row[1]]!=ingest.fingerprint(row):old=None
            session=row[2] if row else "import__codex__"+sid
            valid(session not in groups)
            existing=local.get(row[1] if row else sid,MISSING)
            # An orphaned native cursor cannot safely be rebound to a legacy
            # file with unknown offsets. Identical files need no replacement.
            groups[session]=(old not in (MISSING,digest) or
                             existing is not MISSING and (not row or existing!=ingest.fingerprint(row)))
            planned.append((session,sid,path,name,old,digest,row,existing))
    return groups,planned,warnings

def sources(bundle,scopes,out,plan,writing):
    groups,planned,warnings=plan
    out["warnings"].extend(warnings)
    if not planned:return
    with archive.LOCK:
        check_ready(bundle,scopes)
        pending=[]
        publish=[]
        for session,sid,path,name,old,digest,row,existing in planned:
            if groups[session]:
                if old is MISSING:old=None
                if existing is MISSING:existing=None
            if out.accept("feed/"+sid,old,digest):publish.append((path,name))
            if row and out.accept("cursor/"+sid,existing,ingest.fingerprint(row)):pending.append(row)
        if pending or publish:writing()
        if pending:send_cursors(pending)
        for path,name in publish:
            path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=path.parent) as folder:
                tmp=Path(folder)/"source"
                with bundle.open(name) as stream,tmp.open("xb") as target:
                    shutil.copyfileobj(stream,target,512*1024)
                os.link(tmp,path)

def run(db,bundle,meta,scopes,*,apply=False,policy="skip",plan=None,writing=lambda:None,redirects=None):
    ensure(policy=="skip","api.invalid")
    out=Result(apply)
    with validated():
        valid(meta["format"]=="cogniva-content-1" and set(scopes)<=set(meta["scopes"]))
        if "compiled" in scopes or "history" in scopes:
            sources(bundle,scopes,out,plan or prepare_sources(bundle,meta,scopes),writing)
        if "settings" in scopes:
            prefs=json.loads(bundle.read("workspace/preferences.json"))
            # Use only verified private copies from this import, never a path
            # supplied in the preferences as a redirect.
            if redirects:
                for star in prefs.get("saved",[]):
                    star["uri"]=redirects.get((star["role"],star["uri"]),star["uri"])
            settings(db,prefs,out,writing=writing)
        if "history" in scopes:
            conversations(db,bundle,out)
            if meta.get("omittedTurns"):out["warnings"].append("api.backup_omitted")
        if "compiled" in scopes:
            compiled(db,json.loads(bundle.read("state/compile.json")),out)
        if "resources" in scopes:
            import migration_resources
            migration_resources.restore(db,bundle,out,settings="settings" in scopes)
        return dict(out)
