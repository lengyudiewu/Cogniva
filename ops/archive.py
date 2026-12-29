"""Authenticated transport for explicitly selected Codex transcripts, prior to native ingest.

Only Codex message blocks cross this boundary. OpenViking owns ingestion offsets,
crash reconciliation, memory extraction and per-session commit decisions.
"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from datetime import datetime

from ingest import HEALTH_WINDOW
from studio import Issue, ensure

FEED=Path("/feed")
ROOT=FEED/"sessions"
ACTIVE=FEED/"active"
SESSIONS_URI="viking://user/archive/sessions"
LOCK=threading.Lock()
TRANSFER=threading.Lock()
MAX_LINE=1_500_000
restoring=False

@contextmanager
def transfer(*,restore=False):
    """Do not let a backup see the middle of a restore, or restart ingest
    during a history merge. Never hold the append lock through remote I/O."""
    global restoring
    ensure(TRANSFER.acquire(False),"api.migration_busy")
    try:
        with LOCK:restoring=restore
        yield
    finally:
        with LOCK:restoring=False
        TRANSFER.release()

ID=re.compile(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}(?:_[a-fA-F0-9-]{36})?")
SENSITIVE=re.compile(r"-----BEGIN [^-\n]*PRIVATE KEY-----|(?:(?<![a-zA-Z0-9])sk-|gh[pousr]_|github_pat_|xox[baprs]-)[a-zA-Z0-9_\-]{16,}|(?:bearer\s+|(?:api[_-]?key|password|passwd|access_token|refresh_token|client_secret|secret|私钥|密钥|密码)[\"']?\s*[:=：]\s*[\"']?)[^\s]{4,}",re.I)

def progress():
    try:
        with ACTIVE.open() as signal:
            marker=signal.read()
            started=os.fstat(signal.fileno()).st_mtime
    except FileNotFoundError:marker=""
    try:data=json.loads((FEED/"progress.json").read_text())
    except FileNotFoundError:data=dict(state="paused",sessions=0,messages=0,pending=0)
    generation=data.pop("generation",None)
    if not marker:
        waiting=not (FEED/"paused.json").exists() and (ROOT.is_dir() or data["state"]!="paused")
        data["state"]="pausing" if waiting else "paused"
    else:
        if data["state"]=="paused" or generation not in (None,marker):
            data["state"]="starting"
        heartbeat=started if data["state"]=="starting" else data.get("time",0)
        if time.time()-heartbeat>=HEALTH_WINDOW:data["state"]="failed"
    return marker,data

def state():
    marker,data=progress()
    return dict(data,enabled=bool(marker),generation=marker)

def _start():
    ensure(not restoring,"api.migration_busy")
    ensure(FEED.is_dir(),"api.knowledge_missing")
    ROOT.mkdir(mode=0o700,exist_ok=True)
    tmp=ACTIVE.with_suffix(".new")
    marker=secrets.token_hex(12)
    tmp.write_text(marker)
    (FEED/"paused.json").unlink(missing_ok=True)
    tmp.replace(ACTIVE)
    return marker

def switch(enable):
    if enable:
        start_history()
    else:
        with LOCK:ACTIVE.unlink(missing_ok=True)
    return state()

def start_history():
    with LOCK:
        ensure(not restoring,"api.migration_busy")
        return active_generation() or _start()

def history_generation(d):
    if not (d["memory"] and d["history_generation"]):return ""
    generation=active_generation()
    return generation if generation==d["history_generation"] else ""

def path(sid):
    ensure(ID.fullmatch(sid),"api.invalid")
    # Fixed shard depth is the directory convention of the upstream Codex source.
    h=hashlib.sha256(sid.encode()).hexdigest()
    return ROOT/h[:2]/h[2:4]/h[4:6]/("rollout-"+sid+".jsonl")

def position(file):
    if not file.exists():return 0
    with file.open("rb") as f:
        f.seek(0,os.SEEK_END)
        size=f.tell()
        f.seek(max(0,size-MAX_LINE))
        tail=f.read()
    ensure(tail.endswith(b"\n"),"api.archive_fragment")
    return int(json.loads(tail.splitlines()[-1])["index"])

def encode(sid,offset,items):
    ensure(type(items)==list and 0<len(items)<=100,"api.invalid")
    def pack(d):return (json.dumps(d,ensure_ascii=False,separators=(",",":"))+"\n").encode()
    out=bytearray()
    if offset==0:out.extend(pack(dict(type="session_meta",payload=dict(id=sid),index=0)))
    for i,item in enumerate(items,offset+1):
        ensure(isinstance(item,dict),"api.invalid")
        role=item.get("role")
        text=item.get("text")
        when=item.get("timestamp")
        ensure(role in ("user","assistant") and isinstance(text,str) and text,"api.invalid")
        ensure(not SENSITIVE.search(text),"api.archive_secret")
        ensure(not text.lstrip().startswith(("<environment_context>","<permissions instructions>","<system_",
                                            "# AGENTS.md instructions","<developer_instructions>")),"api.archive_control")
        row=dict(type="response_item",index=i,payload=dict(type="message",role=role,
                 content=[dict(type="input_text" if role=="user" else "output_text",text=text)]))
        if when:
            ensure(isinstance(when,str) and len(when)<=40,"api.invalid")
            row["timestamp"]=datetime.fromisoformat(when).isoformat()
        # Bound the actual JSONL record read by both restore and replay.
        line=pack(row)
        ensure(len(line)<MAX_LINE,"api.too_long")
        out.extend(line)
    return out

# Sequential verification should read a large existing prefix once. Cache only
# a seek position, tied to this exact file revision, never message content.
_verified=None

def verify(file,start,items,offset):
    global _verified
    ensure(type(start)==int and 0<=start<=offset and isinstance(items,list) and
           start+len(items)<=offset,"api.archive_mismatch")
    block=encode(file.stem.removeprefix("rollout-"),start,items)
    with file.open("rb") as stream:
        revision=os.fstat(stream.fileno())
        key=(file,revision.st_ino,revision.st_size,revision.st_mtime_ns)
        if _verified and _verified[:2]==(key,start):
            stream.seek(_verified[2])
        elif start:
            for _ in range(start+1):
                ensure(stream.readline(MAX_LINE).endswith(b"\n"),"api.archive_fragment")
        ensure(stream.read(len(block))==block,"api.archive_mismatch")
        _verified=(key,start+len(items),stream.tell())
    return dict(offset=offset,verified=start+len(items))

def accept(sid,start,items,generation=None):
    file=path(sid)
    with LOCK:
        current=active_generation()
        ensure(current,"api.archive_inactive")
        # A browser may discover the active cycle with an unbound read. All
        # bound requests, including retries, must still match after waiting
        # for the append lock. None is reserved for local, direct callers.
        if generation is not None and (items is not None or generation!=""):
            ensure(generation==current,"api.archive_changed")
        offset=position(file)
        if isinstance(items,dict) and items.keys()=={"verify"}:
            return verify(file,start,items["verify"],offset)
        if items is None:return dict(offset=offset,generation=current)
        ensure(type(start)==int and start>=0 and type(items)==list,"api.invalid")
        if start!=offset:
            # A concurrent uploader may have appended exactly this many
            # different messages. A lost acknowledgment is safe to repeat
            # only if this whole batch is already the tail of the same log.
            ensure(start+len(items)<=offset,"api.object_conflict")
            receipt=verify(file,start,items,offset)
            ensure(receipt["verified"]==offset,"api.object_conflict")
            return dict(receipt,written=False)
        block=encode(sid,offset,items)
        file.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with file.open("ab") as f:
            f.write(block)
            f.flush()
            os.fsync(f.fileno())
        return dict(offset=offset+len(items),written=True)

# The existing connection carries message text only when the workspace owner
# separately enables it for this machine. A re-pair or pause invalidates consent.
def active_generation():
    marker,data=progress()
    return "" if data["state"]=="failed" else marker

def device_status(db):
    import desktop
    d=desktop.device(db)
    if not d or "feed_status" not in d.keys():return None
    status=json.loads(d["feed_status"] or "{}")
    return dict(status,machine=d["machine"],online=bool(desktop.recent(d)),device=d["fingerprint"][:20],
                available=bool(not d["memory"] and status and json.loads(d["roots"])==["*"]),
                enabled=bool(not d["memory"] and d["feed"] and d["feed"]==active_generation()))

def authorize(db,enable,key):
    if not db.in_transaction:db.execute("BEGIN IMMEDIATE")
    if enable:
        s=device_status(db)
        ensure(s and s["device"]==key and s["available"] and s["online"],"api.connection_changed")
        generation=active_generation()
        ensure(generation,"api.archive_inactive")
        db.execute("UPDATE desktop SET feed=? WHERE slot=1 AND substr(fingerprint,1,20)=?",(generation,key))
        ensure(device_status(db)["enabled"],"api.connection_changed")
    else:db.execute("UPDATE desktop SET feed='' WHERE slot=1")
    return dict(ok=True)

def approved(db,secret):
    import desktop
    d=desktop.device(db)
    if not (d and isinstance(secret,str) and len(secret)==64 and
            secrets.compare_digest(hashlib.sha256(secret.encode()).hexdigest(),d["fingerprint"])
            and json.loads(d["roots"])==["*"] and desktop.recent(d)):return None
    return d

def poll(db,status,secret):
    if not db.in_transaction:db.execute("BEGIN IMMEDIATE")
    d=approved(db,secret)
    if not d or not isinstance(status,dict):return False
    if d["memory"] and not history_generation(d):return False
    current={k:v for k,v in status.items() if k in ("seen","pending","blocked","sent") and
             type(v) is int and 0<=v<=1000000000}
    value=json.dumps(current)
    if d["feed_status"]!=value:db.execute("UPDATE desktop SET feed_status=? WHERE slot=1",(value,))
    return bool(not d["memory"] and d["feed"] and d["feed"]==active_generation())

def receive(db,payload,secret):
    import knowledge
    # Serialize authorization changes with the append so a completion,
    # disconnect or opt-out cannot leave a stale writer enabled.
    if not db.in_transaction:db.execute("BEGIN IMMEDIATE")
    d=approved(db,secret)
    ensure(isinstance(payload,dict) and d,"api.object_denied")
    history=bool(d["memory"])
    generation=history_generation(d) if history else d["feed"]
    ensure(generation and generation==active_generation(),"api.object_denied")
    ensure(knowledge.settings(db)["model"],"api.knowledge_model")
    ensure(isinstance(payload.get("id"),str) and type(payload.get("offset",0)) is int,"api.invalid")
    items=payload.get("items")
    if history and items is not None:
        ensure(payload.get("generation")==generation,"api.archive_changed")
    try:return accept(payload["id"],payload.get("offset",0),items,generation=generation)
    except Issue as exc:
        if history and str(exc) in ("api.archive_mismatch","api.archive_fragment","api.archive_secret","api.archive_control"):
            return dict(blocked=True)
        raise
