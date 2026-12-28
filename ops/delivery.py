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
        marker TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL, changed INTEGER NOT NULL,
        resume TEXT, origin TEXT NOT NULL DEFAULT 'legacy')""")
    if not any(row[1]=="resume" for row in db.execute("PRAGMA table_info(forwards)")):
        db.execute("ALTER TABLE forwards ADD COLUMN resume TEXT")
    if not any(row[1]=="origin" for row in db.execute("PRAGMA table_info(forwards)")):
        db.execute("ALTER TABLE forwards ADD COLUMN origin TEXT NOT NULL DEFAULT 'legacy'")
    db.execute("CREATE INDEX IF NOT EXISTS forwards_state ON forwards(state,created)")

def address(db):
    return studio.destination(studio.config(db))

def reply_address(db):
    # The current stdio delegation carries no authenticated inbound session.
    # Never substitute the owner's proactive notification destination.
    return ""

def code(identity):
    return hashlib.sha256(identity.encode()).hexdigest()

def reserve(db,identity,route):
    if not route:return False
    reply=identity.startswith(("codex-","member-"))
    if reply and route!=reply_address(db):return False
    schema(db)
    now=int(time.time())
    db.execute("INSERT OR IGNORE INTO forwards(id,route,state,created,changed,origin) VALUES(?,?,'pending',?,?,?)",
               (code(identity),route,now,now,"reply" if reply else "notification"))
    return True

def enqueue(db,identity,route,text):
    if not route or not isinstance(text,str) or not text.strip():return ""
    if not reserve(db,identity,route):return ""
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
    # Old rows retained only a digest, not the origin. A linked schedule is
    # independently verifiable. Do not forward other ambiguous originals.
    if db.execute("SELECT 1 FROM forwards WHERE origin='legacy' AND state IN ('pending','waiting','contact')").fetchone():
        if any(row[1]=="notices" for row in db.execute("PRAGMA table_info(occurrences)")):
            db.execute("""UPDATE forwards SET origin='notification' WHERE origin='legacy'
                          AND id IN (SELECT notices FROM occurrences WHERE notices IS NOT NULL)""")
        db.execute("""UPDATE forwards SET state='detached',text=NULL,resume=NULL,changed=?
                      WHERE origin='legacy' AND state IN ('pending','waiting','contact')""",(int(time.time()),))

def flush(db):
    schema(db)
    if not SENDER.acquire(blocking=False):return
    try:
        if not db.execute("SELECT 1 FROM forwards WHERE state IN ('waiting','contact')").fetchone():return
        # A new destination and its first notification may commit together. Take
        # one writer snapshot for detaching old rows and choosing the next batch.
        with db:
            if not db.in_transaction:db.execute("BEGIN IMMEDIATE")
            cfg=studio.config(db)
            route=studio.destination(cfg)
            channel=cfg.get("notify")
            db.execute("""UPDATE forwards SET state='detached',text=NULL,resume=NULL,changed=?
                          WHERE state IN ('waiting','contact') AND
                            (route<>? OR origin='legacy' OR (origin='reply' AND route<>?))""",
                       (int(time.time()),route,reply_address(db)))
            rows=db.execute("""SELECT id,route,state,text,resume FROM forwards
                WHERE state IN ('waiting','contact') ORDER BY created,rowid LIMIT 25""").fetchall()
        if not rows or not route or studio.report(cfg).get("live",{}).get(channel)!="connected":return
        if address(db)!=route:return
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
