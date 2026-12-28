"""Lifecycle adapter for OpenViking's packaged 'ingest run'. No second log parser or memory loop."""
import hashlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time

if __name__=="__main__":sys.path.insert(0,"/bundle")
import locker

FEED=Path("/feed")
HOME=Path("/ingest")
OV="http://openviking:1933"
HEALTH_WINDOW=40
stopping=False

def stop(*_):
    global stopping
    stopping=True

def launch():
    role=json.loads((HOME/"role.json").read_bytes())
    token=locker.call("auth/approle/login",role)["auth"]["client_token"]
    key=locker.call("assistant/owner/ov-archive",token=token)["data"]["value"]
    harness=dict(enabled=True,mode="both",paths=[str(FEED/"sessions")],poll_interval_seconds=10,
                 commit=dict(commit_idle_seconds=60))
    cfg={"storage":{"workspace":"/tmp/client"},"ingest":dict(enabled=True,server_url=OV,account="cogniva",user="archive",
                       state_dir=str(HOME/"cursors"),harnesses={"codex":harness})}
    config=Path("/tmp/ov.conf")
    config.write_text(json.dumps(cfg))
    env=dict(os.environ,OPENVIKING_CONFIG_FILE=str(config),OPENVIKING_INGEST_API_KEY=key,
             OPENVIKING_URL=OV,PYTHONDONTWRITEBYTECODE="1")
    return subprocess.Popen(["/app/.venv/bin/openviking-server","ingest","run"],env=env,
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

def snapshot(status,generation=None):
    data=dict(state=status,generation=generation,sessions=0,messages=0,pending=0,time=int(time.time()))
    dbpath=HOME/"cursors/state.db"
    if dbpath.exists():
        try:
            db=sqlite3.connect(dbpath.as_uri()+"?mode=ro",uri=True,timeout=2)
            try:
                n,m,p=db.execute("""SELECT count(*),sum(last_appended_count),
                    sum(CASE WHEN needs_commit=1 OR pend_count>0 THEN 1 ELSE 0 END)
                    FROM ingest_cursor WHERE harness='codex'""").fetchone()
                data.update(sessions=n,messages=m or 0,pending=p or 0)
            finally:db.close()
        except sqlite3.Error:
            if status=="watching":data["state"]="starting"
    tmp=FEED/"progress.new"
    tmp.write_text(json.dumps(data))
    tmp.replace(FEED/"progress.json")

def finish(p):
    if p is None or p.poll() is not None:return
    p.terminate()
    try:p.wait(6)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()

def checkpoint():
    # Give web a consistent copy of the native cursor DB, never access to the
    # importer home, service identity or the live WAL.
    marker=FEED/"checkpoint"
    try:token=marker.read_text()
    except FileNotFoundError:return
    if len(token)!=32 or any(c not in "abcdef0123456789" for c in token):return
    dest=FEED/("cursor-"+token)
    source=HOME/"cursors/state.db"
    temp=FEED/("tmp-"+os.urandom(16).hex())
    try:
        with temp.open("xb"):pass
        if source.is_file():
            with sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=3) as src:
                with sqlite3.connect(temp) as target:src.backup(target)
            src.close()
            target.close()
        if marker.read_text()==token:
            temp.replace(dest)
            marker.unlink(missing_ok=True)
    finally:temp.unlink(missing_ok=True)

# Web can compare paused cursors without mounting /ingest or touching a live WAL.
# Never install SQLite files or SQL from a package. The native store owns its schema.
COLUMNS=("harness,native_session_id,ov_session_id,cursor_kind,cursor_value,locator,title,"
         "last_appended_count,pending_tokens,needs_commit,pend_cursor,pend_count,pend_baseline,"
         "last_committed_at,updated_at")

def portable_cursor(row,inode=None):
    # JsonlLogSource treats a foreign inode as rotation and replays from zero.
    # An offset alone is native: the next consumed batch records the local inode.
    result=list(row)
    for i in (4,10):
        if row[i]:
            value={"offset":json.loads(row[i])["offset"]}
            if inode is not None:value["inode"]=inode
            result[i]=json.dumps(value,separators=(",",":"))
    return result

def fingerprint(row):
    return hashlib.sha256(json.dumps(row,separators=(",",":")).encode()).hexdigest()

def publish_cursors():
    path=HOME/"cursors/state.db"
    index={}
    if path.exists():
        db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
        try:
            index={r[1]:fingerprint(r) for r in db.execute("SELECT "+COLUMNS+" FROM ingest_cursor WHERE harness='codex'")}
        finally:db.close()
    tmp=FEED/"paused.new"
    tmp.write_text(json.dumps(index))
    tmp.replace(FEED/"paused.json")

def restore_cursors():
    request=FEED/"restore.json"
    if not request.is_file():return
    from openviking.ingest.cursor_store import CursorStore
    rows=json.loads(request.read_bytes())
    store=CursorStore(HOME/"cursors")
    try:
        db=sqlite3.connect(store.db_path)
        try:
            with db:
                for row in rows:
                    if row[0]!="codex":raise ValueError()
                    db.execute("INSERT INTO ingest_cursor("+COLUMNS+") VALUES("+",".join("?"*15)+") "
                               "ON CONFLICT(harness,native_session_id) DO NOTHING",row)
        finally:db.close()
    finally:store.close()
    publish_cursors()
    snapshot("paused")
    request.unlink(missing_ok=True)

def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    signal_file=FEED/"active"
    proc=None
    failed=None
    last=None
    report=0
    try:
        while not stopping:
            try:marker=signal_file.read_text()
            except FileNotFoundError:marker=""
            if not marker:
                finish(proc)
                proc=None
                failed=None
                state="paused"
            else:
                if proc and proc.poll() is not None:
                    failed=marker
                    proc=None
                if not proc and failed!=marker:
                    (FEED/"paused.json").unlink(missing_ok=True)
                    if not signal_file.exists():continue
                    try:proc=launch()
                    except (OSError,ValueError,KeyError):failed=marker
                state="watching" if proc else "failed"
            try:
                if state=="paused":
                    if last!=(state,marker) or not (FEED/"paused.json").exists():publish_cursors()
                    restore_cursors()
            except (OSError,ValueError,sqlite3.Error):pass
            if (state,marker)!=last or (proc and time.monotonic()>report):
                snapshot(state,marker)
                last=(state,marker)
                report=time.monotonic()+4
            try:checkpoint()
            except (OSError,sqlite3.Error):pass
            time.sleep(1 if proc else 2)
    finally:finish(proc)

if __name__=="__main__":
    if sys.argv[1:]==["health"]:
        status=json.loads((FEED/"progress.json").read_bytes())
        ok=status.get("state")=="paused" or (
            status.get("state")=="watching" and time.time()-status.get("time",0)<HEALTH_WINDOW)
        raise SystemExit(0 if ok else 1)
    main()
