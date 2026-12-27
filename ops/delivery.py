"""Durable handoff for final text only. A missing receipt never means permission to send twice."""
import hashlib
import json
import threading
import time
import locker
import studio

SENDER=threading.Lock()

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS forwards(
        id TEXT PRIMARY KEY, route TEXT NOT NULL, state TEXT NOT NULL, text TEXT,
        marker TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL, changed INTEGER NOT NULL, resume TEXT)""")
    if not any(row[1]=="resume" for row in db.execute("PRAGMA table_info(forwards)")):
        db.execute("ALTER TABLE forwards ADD COLUMN resume TEXT")
    db.execute("CREATE INDEX IF NOT EXISTS forwards_state ON forwards(state,created)")

def address(db):
    return studio.destination(studio.config(db))

def code(identity):
    return hashlib.sha256(identity.encode()).hexdigest()

def reserve(db,identity,route):
    if not route:return
    schema(db)
    now=int(time.time())
    db.execute("INSERT OR IGNORE INTO forwards(id,route,state,created,changed) VALUES(?,?,'pending',?,?)",
               (code(identity),route,now,now))

def enqueue(db,identity,route,text):
    if not route or not isinstance(text,str) or not text.strip():return ""
    reserve(db,identity,route)
    uid=code(identity)
    db.execute("UPDATE forwards SET state='waiting',text=?,changed=? WHERE id=? AND state='pending' AND route=?",
               (text,int(time.time()),uid,route))
    return uid

def finish(db,identity,text):
    schema(db)
    row=db.execute("SELECT route FROM forwards WHERE id=?",(code(identity),)).fetchone()
    if row and text:enqueue(db,identity,row[0],text)
    elif row:
        db.execute("UPDATE forwards SET state='skipped',changed=? WHERE id=? AND state='pending'",
                   (int(time.time()),code(identity)))

def recover(db):
    schema(db)
    db.execute("UPDATE forwards SET state='unconfirmed',text=NULL,resume=NULL,changed=? WHERE state='sending'",(int(time.time()),))

def flush(db):
    schema(db)
    if not SENDER.acquire(blocking=False):return
    try:
        rows=db.execute("""SELECT id,route,state,text,resume FROM forwards
            WHERE state IN ('waiting','contact') ORDER BY created,rowid LIMIT 25""").fetchall()
        if not rows:return
        cfg=studio.config(db)
        route=address(db)
        channel=cfg.get("notify")
        # Account changes must never forward previously private text to a different person.
        db.execute("""UPDATE forwards SET state='detached',text=NULL,resume=NULL,changed=?
                      WHERE state IN ('waiting','contact') AND route<>?""",(int(time.time()),route))
        db.commit()
        if not route or studio.report(cfg).get("live",{}).get(channel)!="connected":return
        marker=str(locker.read("weixin-stamp.json","") or "") if channel=="weixin" else ""
        # One stale context applies to the entire contact, including later arrivals.
        if channel=="weixin" and (not marker or db.execute(
                "SELECT 1 FROM forwards WHERE route=? AND state='contact' AND marker=? LIMIT 1",
                (route,marker)).fetchone()):
            db.execute("UPDATE forwards SET state='contact',marker=?,changed=? WHERE route=? AND state='waiting'",
                       (marker,int(time.time()),route))
            db.commit()
            return
        batch=[]
        total=0
        # Hermes treats short, unmarked Weixin lines as separate chat bubbles.
        divider="\n\n----\n\n" if channel=="weixin" else "\n\n"
        limit=1950 if channel=="weixin" else 2500
        resume=None
        for uid,target,state,text,cursor in rows:
            if target!=route:continue
            # Preserve the exact prior batch when finishing a partial delivery.
            if batch and (cursor!=resume or total+len(text)>limit):break
            if db.execute("UPDATE forwards SET state='sending',changed=? WHERE id=? AND state=?",
                          (int(time.time()),uid,state)).rowcount:
                resume=cursor
                batch.append((uid,text))
                total+=len(text)+len(divider)
        db.commit()
        if not batch:return
        outcome="unconfirmed"
        try:
            if address(db)!=route:outcome="detached"
            else:
                payload=dict(text=divider.join(body for _,body in batch),_internal_codex=True,_route=route)
                if resume:payload["_resume"]=json.loads(resume)
                receipt=studio.handle(db,{},"deliver",payload)
                if receipt.get("ok") is True:
                    outcome="sent"
                elif receipt.get("resume") and channel=="weixin":
                    resume=json.dumps(receipt["resume"])
                    outcome="contact"
        except studio.Issue as e:
            if str(e)=="api.wx_first":outcome="contact"
            elif str(e)=="api.disconnected":outcome="detached"
            elif str(e) in ("api.channel_offline","api.choose_channel"):outcome="waiting"
        finally:
            retry=outcome in ("contact","waiting")
            db.executemany("""UPDATE forwards SET state=?,marker=?,text=?,resume=?,changed=? WHERE id=? AND state='sending'""",
                 [(outcome,marker,text if retry else None,resume if retry else None,int(time.time()),uid)
                  for uid,text in batch])
            db.commit()
    finally:SENDER.release()
