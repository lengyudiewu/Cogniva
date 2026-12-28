"""Authenticated transport for explicitly selected Codex transcripts, prior to native ingest.

Only Codex message blocks cross this boundary. OpenViking owns ingestion offsets,
crash reconciliation, memory extraction and per-session commit decisions.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import threading
from datetime import datetime

from studio import ensure

FEED=Path("/feed")
ROOT=FEED/"sessions"
ACTIVE=FEED/"active"
LOCK=threading.Lock()
ID=re.compile(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}(?:_[a-fA-F0-9-]{36})?")
SENSITIVE=re.compile(r"-----BEGIN [^-\n]*PRIVATE KEY-----|(?:(?<![a-zA-Z0-9])sk-|gh[pousr]_|github_pat_|xox[baprs]-)[a-zA-Z0-9_\-]{16,}|(?:bearer\s+|(?:api[_-]?key|password|passwd|access_token|refresh_token|client_secret|secret|私钥|密钥|密码)[\"']?\s*[:=：]\s*[\"']?)[^\s]{4,}",re.I)

def state():
    enabled=ACTIVE.is_file()
    try:data=json.loads((FEED/"progress.json").read_text())
    except FileNotFoundError:data=dict(state="paused",sessions=0,messages=0,pending=0)
    if not enabled:data["state"]="paused"
    elif data["state"]=="paused":data["state"]="starting"
    return dict(data,enabled=enabled)

def switch(enable):
    with LOCK:
        if enable:
            ensure(FEED.is_dir(),"api.knowledge_missing")
            ROOT.mkdir(mode=0o700,exist_ok=True)
            tmp=ACTIVE.with_suffix(".new")
            tmp.write_text(secrets.token_hex(12))
            tmp.replace(ACTIVE)
        else:ACTIVE.unlink(missing_ok=True)
    return state()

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
        f.seek(max(0,size-500000))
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
        ensure(role in ("user","assistant") and isinstance(text,str) and 0<len(text.encode())<210000,"api.invalid")
        ensure(not SENSITIVE.search(text),"api.archive_secret")
        ensure(not text.lstrip().startswith(("<environment_context>","<permissions instructions>","<system_",
                                            "# AGENTS.md instructions","<developer_instructions>")),"api.archive_control")
        row=dict(type="response_item",index=i,payload=dict(type="message",role=role,
                 content=[dict(type="input_text" if role=="user" else "output_text",text=text)]))
        if when:
            ensure(isinstance(when,str) and len(when)<=40,"api.invalid")
            row["timestamp"]=datetime.fromisoformat(when).isoformat()
        out.extend(pack(row))
    return out

def accept(sid,start,items,generation=None):
    file=path(sid)
    with LOCK:
        ensure(ACTIVE.is_file() and (not generation or active_generation()==generation),"api.archive_inactive")
        offset=position(file)
        if items is None or start!=offset:return dict(offset=offset)
        block=encode(sid,offset,items)
        file.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with file.open("ab") as f:
            f.write(block)
            f.flush()
            os.fsync(f.fileno())
        return dict(offset=offset+len(items))

# The existing connection carries message text only when the workspace owner
# separately enables it for this machine. A re-pair or pause invalidates consent.
def active_generation():
    try:return ACTIVE.read_text()
    except FileNotFoundError:return ""

def device_status(db):
    import desktop
    d=desktop.device(db)
    if not d or "feed_status" not in d.keys():return None
    status=json.loads(d["feed_status"] or "{}")
    return dict(status,machine=d["machine"],online=bool(desktop.recent(d)),device=d["fingerprint"][:20],
                available=bool(status and json.loads(d["roots"])==["*"]),
                enabled=bool(d["feed"] and d["feed"]==active_generation()))

def authorize(db,enable,key):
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
    d=approved(db,secret)
    if not d or not isinstance(status,dict):return False
    current={k:v for k,v in status.items() if k in ("seen","pending","blocked","sent") and
             type(v) is int and 0<=v<=1000000000}
    value=json.dumps(current)
    if d["feed_status"]!=value:db.execute("UPDATE desktop SET feed_status=? WHERE slot=1",(value,))
    return bool(d["feed"] and d["feed"]==active_generation())

def receive(db,payload,secret):
    import knowledge
    d=approved(db,secret)
    ensure(isinstance(payload,dict) and d and d["feed"] and d["feed"]==active_generation(),"api.object_denied")
    ensure(knowledge.settings(db)["model"],"api.knowledge_model")
    ensure(isinstance(payload.get("id"),str) and type(payload.get("offset",0)) is int,"api.invalid")
    return accept(payload["id"],payload.get("offset",0),payload.get("items"),generation=d["feed"])
