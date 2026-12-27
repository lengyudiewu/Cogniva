"""Manual and timed content snapshots use exactly the same native OVPack exports.

Never read an OpenBao credential tree, live auth files, or the workspace SQL dump.
A content package is private and deliberately portable. It is not a system image.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request,ProxyHandler,build_opener
import zipfile

import archive, knowledge, meter, studio, synthesis, viking
from studio import ensure

def location(uid):
    import app
    ensure(bool(re.fullmatch("[a-f0-9]{32}",uid)),"api.invalid")
    folder=app.STATE/"exports"
    ensure(folder.resolve()==folder,"api.object_denied")
    folder.mkdir(mode=0o700,exist_ok=True)
    target=folder/(uid+".zip")
    ensure(target.resolve()==target,"api.object_denied")
    return target

def store(bundle,name,data):
    bundle.writestr(name,json.dumps(data,ensure_ascii=False,separators=(",",":")).encode(),compress_type=zipfile.ZIP_DEFLATED)

def document_tags(bundle,client,uri,report,name):
    # Per-directory OVPack carries text and vectors, but not the retrieval tags.
    # Match the native manifest, so a concurrent addition cannot enter this snapshot.
    if uri not in (viking.LIBRARY,viking.INBOX) and uri!=f"viking://user/{client.user}/resources/notebook":
        return None
    files={e["path"]:e["sha256"] for e in report["entries"] if e["kind"]=="file"
           and e["path"].endswith(".md") and all(not s.startswith(".") for s in e["path"].split("/"))}
    # Native recursive ls stops at three levels. The OVPack manifest
    # tells us exactly how far tree must descend for a deeper snapshot.
    depth=max((p.count("/")+1 for p in files),default=0)
    key=name+".tags.jsonl"
    with bundle.open(key,"w",force_zip64=True) as out:
        offset=0
        while files:
            if depth>3:
                page=client.raw("fs/tree",uri=uri,output="original",include_tags="true",
                                level_limit=depth,offset=offset,limit=250)
            else:
                page=client.ls(uri,recursive="true",sort_by="name",sort_order="asc",offset=offset,limit=250)
            for row in page["result"]:
                if row.get("isDir") or not row["uri"].startswith(uri+"/"):continue
                path=row["uri"][len(uri)+1:]
                if path not in files:continue
                digest=files.pop(path)
                tags=[s for s in (row.get("tags") or []) if s.partition("=")[1] and s.partition("=")[0] in ("title","kind","by","origin","issue")]
                # Include untagged files too. Recovery must restrict every inbox item,
                # including those that would otherwise inherit the author’s write grant.
                line=dict(path=path,sha256=digest,tags=tags)
                out.write((json.dumps(line,ensure_ascii=False)+"\n").encode())
            if not page.get("has_more"):break
            ensure(page["result"],"api.backup_corrupt")
            offset+=len(page["result"])
        ensure(not files,"api.backup_changed")
    return key

def history_resources(client,uri):
    # Export sibling folders directly. OVPack cannot export a loose file,
    # so in that case filter the parent snapshot before adding it to the ZIP.
    folders=[]
    offset=0
    while True:
        page=client.ls(uri,offset=offset,limit=250,sort_by="name",sort_order="asc")
        for row in page["result"]:
            child=row["uri"]
            if child==uri+"/reports":continue
            ensure(viking.path_ok(child,[uri]) and child.rsplit("/",1)[0]==uri,"api.backup_changed")
            if not row["isDir"]:return [uri]
            folders.append(child)
        if not page.get("has_more"):return folders
        ensure(page["result"],"api.backup_changed")
        offset+=len(page["result"])

def pack(bundle,client,uri,meta,folder):
    # When an upstream index is still building, OV can export all documents and
    # index metadata but no dense vectors. Record this explicitly in the manifest.
    for dense in (True,False):
        req=Request(viking.SERVICE+"/api/v1/pack/export",
            json.dumps(dict(uri=uri,include_vectors=dense,wait=True)).encode(),
            {"Content-Type":"application/json","X-API-Key":client.key,"X-OpenViking-Agent":client.user})
        try:
            res=build_opener(ProxyHandler({}),viking.Direct()).open(req,timeout=240)
            break
        except HTTPError as e:
            if e.code==400 and dense and b"incomplete OpenViking vector index snapshot" in e.read(8192):continue
            raise
    name="ov/"+uri.removeprefix("viking://").replace("/","_")+".ovpack"
    with res,tempfile.TemporaryFile(dir=folder) as tmp:
        shutil.copyfileobj(res,tmp,1024*512)
        tmp.seek(0)
        data=None
        with zipfile.ZipFile(tmp,"r") as native:
            manifest=next((entry for entry in native.namelist() if entry.endswith("/_ovpack/manifest.json")),None)
            ensure(manifest and native.testzip() is None,"api.backup_corrupt")
            report=json.loads(native.read(manifest))
            ensure(report.get("content_sha256") and report.get("kind"),"api.backup_corrupt")
            if uri==f"viking://user/{client.user}/resources" and "compiled" not in meta["scopes"]:
                import migration_ov
                data,report=migration_ov.history_pack(native,uri,report,dense)
                if data is None:return
        if data is None:
            tmp.seek(0)
            with bundle.open(name,"w",force_zip64=True) as out:shutil.copyfileobj(tmp,out,1024*512)
        else:bundle.writestr(name,data)
    package=dict(file=name,uri=uri,vectors=dense,role=client.user,sha256=report["content_sha256"])
    labels=document_tags(bundle,client,uri,report,name)
    if labels:package["tags"]=labels
    meta["packages"].append(package)

def checkpoint(bundle,uid):
    marker=archive.FEED/"checkpoint"
    cursor=archive.FEED/("cursor-"+uid)
    ensure(archive.FEED.is_dir(),"api.knowledge_missing")
    temp=archive.FEED/("checkpoint-"+uid)
    with temp.open("x") as f:f.write(uid)
    temp.replace(marker)
    try:
        for _ in range(80):
            if cursor.exists():break
            time.sleep(.25)
        ensure(cursor.is_file() and cursor.resolve()==cursor,"api.backup_cursor")
        if cursor.stat().st_size:
            src=sqlite3.connect(cursor.as_uri()+"?mode=ro&immutable=1",uri=True)
            try:
                ensure(src.execute("PRAGMA quick_check").fetchone()[0]=="ok","api.backup_corrupt")
                kinds=src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                ensure(kinds==[("ingest_cursor",)],"api.backup_cursor")
            finally:src.close()
            bundle.write(cursor,"state/ingest.sqlite",compress_type=zipfile.ZIP_DEFLATED)
    finally:
        if marker.exists() and marker.read_text()==uid:marker.unlink(missing_ok=True)
        cursor.unlink(missing_ok=True)

def sources(bundle,db,meta):
    # Cursor capture precedes the file-size cut. Appends after the cut remain in
    # the live store for the next backup. Never hold the upload lock while copying.
    with archive.LOCK:
        paths=[] if not archive.ROOT.exists() else [
            (p,p.stat().st_size) for p in archive.ROOT.glob("*/*/*/rollout-*.jsonl")
            if p.resolve()==p and p.is_file() and archive.ID.fullmatch(p.stem.removeprefix("rollout-"))]
    for p,size in paths:
        name="feed/"+p.relative_to(archive.FEED).as_posix()
        with p.open("rb") as source,bundle.open(name,"w",force_zip64=True) as out:
            left=size
            while left:
                chunk=source.read(min(512*1024,left))
                ensure(chunk,"api.backup_corrupt")
                out.write(chunk)
                left-=len(chunk)
    meta["sessions"]=len(paths)
    meta["omittedTurns"]=0
    with bundle.open("workspace/conversations.jsonl","w",force_zip64=True) as out:
        # Select visible text only. Session cookies, live model configs and keys
        # are intentionally absent from a content backup.
        # Older workspaces may predate the workbench profile.
        profiles=dict(db.execute("SELECT chat,persona FROM chat_options")) if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_options'").fetchone() else {}
        for r in db.execute("""SELECT c.id,c.title,c.folder,c.archived,c.created,c.pin,
           t.id AS turn,t.question,t.answer,t.ts FROM chats c LEFT JOIN turns t ON c.id=t.chat ORDER BY c.id,t.id"""):
            data=dict(r,persona=profiles.get(r['id'],'personal'))
            if any(archive.SENSITIVE.search(v) for v in data.values() if isinstance(v,str)):
                meta["omittedTurns"]+=1
                continue
            out.write((json.dumps(data,ensure_ascii=False)+"\n").encode())

def preferences(bundle,db):
    cfg=studio.config(db)
    public={k:cfg[k] for k in ("workName","workAvatar","recall","active") if k in cfg}
    # No URLs, avatars fetched from private services, API credentials, live
    # access grants, delivery addresses, device keys or pairing codes.
    public["profile"]={k:v for k,v in cfg.get("profile",{}).items() if k in ("name","avatar","call","style")
        and isinstance(v,str) and not archive.SENSITIVE.search(v)}
    public["models"]={role:{k:m[k] for k in ("provider","native","id") if k in m} for role,m in
        {"main":cfg.get("model"),**cfg.get("routes",{})}.items() if m}
    public["members"]=[dict(provider=kind.partition(":")[0],name=name)
                       for kind,name in db.execute("SELECT kind,name FROM external_members")]
    public["zone"]=db.execute("SELECT zone FROM owner").fetchone()[0]
    public["prices"]=meter.prices(db)
    public["portal"]=meter.preference(db,"home",{})
    public["saved"]=[dict(row) for row in db.execute("SELECT role,uri,ts FROM library_stars")]
    import migration_local
    migration_local.include_hints(db,public)
    store(bundle,"workspace/preferences.json",public)

def build(db,uid,scopes):
    target=location(uid)
    ensure(not target.exists(),"api.backup_exists")
    temp=target.with_suffix(".building")
    meta=dict(format="cogniva-content-1",created=int(time.time()),scopes=scopes,packages=[])
    last_update=0
    def progress(step,periodic=False):
        nonlocal last_update
        if periodic and time.monotonic()-last_update<1:return
        last_update=time.monotonic()
        inventory=dict(scopes=scopes,phase=step,stored=len(meta["packages"]))
        db.execute("UPDATE occurrences SET route=? WHERE id=? AND state='working'",(json.dumps(inventory),uid))
        db.commit()
    try:
        with temp.open("xb") as out,zipfile.ZipFile(out,"w",allowZip64=True) as bundle:
            os.fchmod(out.fileno(),0o600)
            if "history" in scopes:
                if any(archive.ROOT.glob("*/*/*/rollout-*.jsonl")):
                    progress("checkpoint")
                    checkpoint(bundle,uid)
                    meta["checkpoint"]=True
                progress("sources")
                sources(bundle,db,meta)
            if "settings" in scopes:
                knowledge.bookmarks(db)
                preferences(bundle,db)
            roots=[]
            if "knowledge" in scopes:roots.extend([viking.LIBRARY,viking.INBOX])
            if "memory" in scopes:roots.append(knowledge.SKILLS)
            if "compiled" in scopes:
                roots.append(viking.COMPILED)
                import migration_local
                store(bundle,"state/compile.json",migration_local.include_receipts(db,synthesis.status(viking.Client())))
            if roots or "history" in scopes:progress("exporting")
            for role in viking.READERS:
                branches=[]
                if "history" in scopes:
                    branches.append("sessions")
                    if role not in viking.AGENTS:branches.append("resources")
                if "compiled" in scopes and role!="owner" and "resources" not in branches:
                    branches.append("resources/reports")
                if "memory" in scopes and role in viking.AGENTS:branches.append("resources/notebook")
                if "memory" in scopes:branches+=["memories","peers","skills"]
                uris=(roots if role=="owner" else [])+["viking://user/"+role+"/"+k for k in branches]
                if not uris:continue
                client=viking.Client(role)
                for uri in uris:
                    try:
                        if uri==f"viking://user/{role}/resources" and "compiled" not in scopes:
                            selected=history_resources(client,uri)
                        else:selected=[uri] if client.ls(uri,limit=1)["result"] else []
                    except HTTPError as e:
                        if e.code==404:continue
                        raise
                    for branch in selected:
                        pack(bundle,client,branch,meta,target.parent)
                        progress("exporting",True)
            store(bundle,"manifest.json",meta)
        progress("verifying")
        with zipfile.ZipFile(temp) as bundle:
            ensure(bundle.testzip() is None,"api.backup_corrupt")
        with temp.open("rb") as f:checksum=hashlib.file_digest(f,"sha256").hexdigest()
        temp.replace(target)
        detail="api.backup_vectors" if any(not f["vectors"] for f in meta["packages"]) else None
        if meta.get("omittedTurns"):detail="api.backup_both" if detail else "api.backup_omitted"
        # Keep only the inventory for the receipt. Paths, objects and their
        # hashes live in the package, not in a second library index.
        inventory=dict(scopes=scopes,packages=len(meta["packages"]),sessions=meta.get("sessions"),
                       omitted=meta.get("omittedTurns",0),rebuild=sum(not p["vectors"] for p in meta["packages"]))
        db.execute("""UPDATE occurrences SET state='done',detail=?,route=?,bytes=?,checksum=?
                      WHERE id=?""",(detail,json.dumps(inventory),target.stat().st_size,checksum,uid))
        db.commit()
    finally:temp.unlink(missing_ok=True)

class Download:
    def __init__(self,file,length,uid):
        self.stream=file.open("rb")
        self.headers=[("Content-Type","application/zip"),("Content-Length",str(length)),
                      ("Content-Disposition",'attachment; filename="Cogniva-'+uid+'.zip"')]
    def __iter__(self):
        try:yield from iter(lambda:self.stream.read(512*1024),b"")
        finally:self.close()
    def close(self):self.stream.close()

def download(db,d):
    uid=d["id"]
    file=location(uid)
    row=db.execute("SELECT bytes,checksum FROM occurrences WHERE id=? AND state='done' AND kind='backup'",(uid,)).fetchone()
    ensure(row and file.is_file() and file.stat().st_size==row["bytes"],"api.backup_missing")
    result=Download(file,row["bytes"],uid)
    try:
        ensure(hashlib.file_digest(result.stream,"sha256").hexdigest()==row["checksum"],"api.backup_corrupt")
        result.stream.seek(0)
        return result
    except Exception:
        result.close()
        raise
