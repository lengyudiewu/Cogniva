"""Desktop binding and links to native Paperclip issues. Shared by UI and Hermes."""
import ntpath, hashlib, json, secrets, time, uuid, threading
from urllib.request import Request, build_opener, ProxyHandler
from locker import vault

class Problem(Exception):pass

def require(condition,message):
    if not condition:raise Problem(message)

def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS desktop(
      slot INTEGER PRIMARY KEY, fingerprint TEXT, machine TEXT, roots TEXT, seen REAL, catalog TEXT, code TEXT);
    CREATE TABLE IF NOT EXISTS jobs(
      id TEXT PRIMARY KEY, device TEXT, root TEXT, thread TEXT, kind TEXT, prompt TEXT, state TEXT,
      created REAL, issue TEXT, number TEXT, run TEXT, answer TEXT, turn TEXT, origin TEXT);
    """)
    db.execute("CREATE TABLE IF NOT EXISTS followups(id TEXT PRIMARY KEY,job TEXT,kind TEXT,prompt TEXT,state TEXT,created REAL)")
    for table,column,default in [("desktop","models","[]"),("jobs","model",""),("desktop","folders","null"),("jobs","can_steer",""),("desktop","choices","[]"),("jobs","effort",""),("jobs","speed","")]:
        if not any(row[1]==column for row in db.execute("PRAGMA table_info("+table+")")):
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")

def device(db,slot=1):
    return db.execute("SELECT * FROM desktop WHERE slot=?",(slot,)).fetchone()

def recent(d):
    return d and time.time()-d["seen"]<14

def local_path(path):
    drive, tail=ntpath.splitdrive(path)
    return len(drive)==2 and drive[0].isascii() and drive[0].isalpha() and drive[1]==":" and tail.startswith(("\\","/")) and ":" not in tail

def public(d):
    roots=json.loads(d["roots"])
    machine=roots==["*"]
    seen={}
    for t in json.loads(d["catalog"]):
        if t.get("archived"):continue
        prev=seen.get(t["id"])
        if not prev or float(prev["updated"] or 0)<float(t["updated"] or 0):seen[t["id"]]=t
    threads=list(seen.values())
    groups=json.loads(d["folders"]) if machine else None
    if groups is None:
        paths=list(dict.fromkeys(t["root"] for t in threads)) if machine else roots
        groups=[dict(path=path,name=ntpath.basename(path),id="") for path in paths]
        for t in threads:t["group"]=t["root"]
    else:
        # One project may have multiple roots. Keep the native order and one owner per path.
        owners,projects={},{}
        for folder in groups:
            path=folder["path"]
            if ntpath.normcase(path) in owners:continue
            owner=projects.setdefault(folder["id"],folder)
            owners[ntpath.normcase(path)]=owner["path"]
        groups=list(projects.values())
        for t in threads:
            path=t.get("group")
            t["group"]=owners.get(ntpath.normcase(path)) if path else None
    return dict(machine=d["machine"],projects=[g["path"] for g in groups],groups=groups,
                allProjects=machine,online=bool(recent(d)),code=d["code"],threads=threads,models=json.loads(d["models"]),choices=json.loads(d["choices"]) if "choices" in d.keys() else [])

def listing(db):
    d=device(db)
    if not d:return []
    job=db.execute("SELECT prompt FROM jobs WHERE device=? AND state IN ('working','queued','assigning') ORDER BY created LIMIT 1",(d["fingerprint"],)).fetchone()
    return [dict(name="Codex",platform="本地",task=job[0][:120] if job else d["machine"],
                 status="offline" if not recent(d) else "busy" if job else "idle")]

def snapshot(db,private=True):
    d=device(db)
    pending=device(db,2)
    out={"device":public(d) if d else None,"tasks":[]}
    if private and recent(pending):
        out["request"]={k:v for k,v in public(pending).items() if k!="threads"}
    if d:
        rows=db.execute("""SELECT id,root,thread,kind,prompt,state,created,number,answer,turn,model,effort,speed,can_steer FROM jobs
        WHERE device=? ORDER BY created DESC LIMIT 80""",(d["fingerprint"],))
        out["tasks"]=[dict(r) for r in rows if r["kind"]!="history" or (private and r["state"] not in ("done","failed"))]
        for t in out["tasks"]:
            t["followups"]=[]
        by_id={t["id"]:t for t in out["tasks"]}
        for x in db.execute("select id,job,kind,prompt,state from followups where job in (select id from jobs where device=? order by created desc limit 80) and state!='dispatched' order by created",(d["fingerprint"],)):
            if x["job"] in by_id:by_id[x["job"]]["followups"].append(dict(x))
    return out

def pc(c,path,data=None,run=None):
    headers={"Authorization":"Bearer "+c["token"],"Content-Type":"application/json"}
    if run:headers["X-Paperclip-Run-Id"]=run
    req=Request("http://paperclip:3100/api/"+path, None if data is None else json.dumps(data).encode(),headers,
                method="PATCH" if run else "POST" if data else "GET")
    with build_opener(ProxyHandler({})).open(req,timeout=12) as f:return json.load(f)

def handle(db,action,f,origin="web"):
    if action=="status":return snapshot(db,origin=="web")
    if action=="approve" and origin=="web":
        db.execute("BEGIN IMMEDIATE")
        p=device(db,2)
        require(recent(p) and p["code"]==f.get("code"),"api.pairing_expired")
        require(not device(db),"api.disconnect")
        db.execute("UPDATE desktop SET slot=1 WHERE slot=2")
        return snapshot(db)
    d=device(db)
    require(d,"api.local")
    key=d["fingerprint"]
    if action=="forget" and origin=="web":
        db.execute("BEGIN IMMEDIATE")
        require(not db.execute("SELECT 1 FROM jobs WHERE device=? AND state NOT IN ('done','failed','stopped')",(key,)).fetchone(),"api.wait_task")
        db.execute("DELETE FROM desktop")
        return {}
    if action=="followup" and origin=="web":
        mode=f.get("mode")
        text=f.get("prompt","").strip()
        require(mode in ("queue","steer") and 0<len(text)<=16000 and recent(d),"api.connection")
        db.execute("BEGIN IMMEDIATE")
        j=db.execute("select * from jobs where device=? and id=? and kind='send' and state='working'",(key,f.get("id"))).fetchone()
        require(j and j["can_steer"] and j["thread"],"api.inactive_turn")
        require(not db.execute("select 1 from followups where job=? and state='pending' and kind=?",(j["id"],mode)).fetchone(),"api.pending")
        db.execute("insert into followups values(?,?,?,?,?,?)",(str(uuid.uuid4()),j["id"],mode,text,"pending",time.time()))
        return {"ok":True}
    if action=="stop":
        changed=db.execute("UPDATE jobs SET state='stopping' WHERE id=? AND device=? AND state='working'",(f.get("id"),key))
        require(changed.rowcount,"api.inactive_task")
        return {"ok":True}
    if origin=="web" and action=="history-result":
        row=db.execute("SELECT state,answer FROM jobs WHERE id=? AND device=? AND kind='history'",(f.get("id"),key)).fetchone()
        require(row,"api.expired_history")
        return dict(row)
    require(action in ("send","read") or action=="history" and origin=="web","api.action")
    require(recent(d),"api.offline")
    root,tid,prompt=f.get("root",""),f.get("thread",""),f.get("prompt","").strip()
    roots=json.loads(d["roots"])
    require((local_path(root) or root==":recent" and not tid and action=="send" and origin=="web") if roots==["*"] else root in roots,"api.path")
    if tid:
        if action in ("send","history"):
            require(not any(t["id"]==tid and t.get("archived") for t in json.loads(d["catalog"])),"api.archived")
        require(any(x["id"]==tid and x["root"]==root for x in json.loads(d["catalog"])) or
                db.execute("SELECT 1 FROM jobs WHERE device=? AND root=? AND thread=?",(key,root,tid)).fetchone(),"api.chat_select")
    require((action in ("read","history") and tid) or (action=="send" and 0<len(prompt)<=16000),"api.task_length")
    model=f.get("model","") if action=="send" else ""
    require(not model or model in json.loads(d["models"]),"api.models_changed")
    effort=f.get("effort","") if action=="send" else ""
    speed=f.get("speed","") if action=="send" else ""
    if effort or speed:
        choices=json.loads(d["choices"]) if "choices" in d.keys() else []
        thread=next((t for t in json.loads(d["catalog"]) if t["id"]==tid),{})
        actual=model or thread.get("model") or next((m["name"] for m in choices if m.get("default")),"")
        choice=next((m for m in choices if m["name"]==actual),{})
        require(isinstance(effort,str) and (not effort or effort in choice.get("efforts",[])),"api.model_effort")
        require(isinstance(speed,str) and (speed in ("","default") or speed in choice.get("tiers",[])),"api.model_speed")
    jid=uuid.uuid4().hex
    db.execute("BEGIN IMMEDIATE")
    require(device(db) and device(db)["fingerprint"]==key,"api.device_changed")
    require(not db.execute("SELECT 1 FROM jobs WHERE device=? AND state NOT IN ('done','failed','stopped')",(key,)).fetchone(),"api.busy")
    db.execute("INSERT INTO jobs(id,device,root,thread,kind,prompt,state,created,origin,model,effort,speed) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (jid,key,root,tid,action,prompt,"assigning" if action=="send" else "queued",time.time(),origin,model,effort,speed))
    db.commit()
    if action in ("read","history"):return {"id":jid}
    try:
        c=vault("paperclip-codex")
        issue=pc(c,"companies/"+c["company"]+"/issues",{"title":prompt.splitlines()[0][:96]+" · "+jid[:8],
             "description":prompt,"status":"todo","assigneeAgentId":c["agent"]})
        db.execute("UPDATE jobs SET issue=?,number=? WHERE id=?",(issue["id"],issue["identifier"],jid))
        return {"id":jid,"number":issue["identifier"]}
    except Exception:
        db.execute("UPDATE jobs SET state='failed',answer='未确认工单创建，未发送给电脑。' WHERE id=?",(jid,))
        db.commit()
        raise Problem("api.paperclip_task") from None

def wake(db,run):
    # Hold the native HTTP adapter run while the outbound desktop processes its issue.
    if not run:return
    c=None
    for _ in range(20):
        job=db.execute("SELECT * FROM jobs WHERE state='assigning' AND issue IS NOT NULL").fetchone()
        if job:
            c=vault("paperclip-codex")
            issue=pc(c,"issues/"+job["issue"])
            if issue.get("checkoutRunId")==run and issue["assigneeAgentId"]==c["agent"]:break
        time.sleep(.25)
    else:return
    db.execute("UPDATE jobs SET run=?,state='queued' WHERE id=? AND state='assigning'",(run,job["id"]))
    db.commit()
    while True:
        state=db.execute("SELECT state FROM jobs WHERE id=?",(job["id"],)).fetchone()[0]
        if state in ("done","failed","stopped"):return
        time.sleep(.6)

def notify(text):
    # Reuse the configured destination and native Hermes delivery.
    import app, studio
    try:
        with app.connect() as db:
            target=studio.config(db).get("notify")
            if target:
                studio.handle(db,{},"deliver",{"text":text,"_internal_codex":True})
    except Exception:
        # The original remains available in Agent. Never repeat an ambiguous send.
        return

def poll(db,f,secret):
    require(isinstance(secret,str) and len(secret)==64,"api.identity")
    key=hashlib.sha256(secret.encode()).hexdigest()
    roots=f.get("roots",[])
    require(isinstance(roots,list) and 0<len(roots)<=32 and all(isinstance(x,str) and x for x in roots),"api.missing_project")
    db.execute("BEGIN IMMEDIATE")
    d=device(db)
    if not d or d["fingerprint"]!=key:
        if not f.get("join"):return {"unbound":True}
        p=device(db,2)
        if recent(p) and p["fingerprint"]!=key:return {"waiting":True}
        code=p["code"] if p and p["fingerprint"]==key and json.loads(p["roots"])==roots and p["machine"]==f["machine"][:100] else secrets.token_hex(4)
        db.execute("REPLACE INTO desktop(slot,fingerprint,machine,roots,seen,catalog,code) VALUES(2,?,?,?,?,?,?)",(key,f["machine"][:100],json.dumps(roots),time.time(),"[]",code))
        return {"waiting":True,"code":code}
    require(json.loads(d["roots"])==roots,"api.scope")
    models=f.get("models")
    if isinstance(models,list):
        # Older connectors supply model names only.
        choices=[m for m in models if isinstance(m,dict) and isinstance(m.get("name"),str)]
        names=[m if isinstance(m,str) else m["name"] for m in models if isinstance(m,str) or m in choices]
        db.execute("UPDATE desktop SET models=?,choices=? WHERE slot=1",(json.dumps([m for m in names if 0<len(m)<180]),json.dumps(choices)))
    if roots==["*"] and isinstance(f.get("groups"),list):
        groups=[]
        for g in f["groups"]:
            if not local_path(g.get("path","")):continue
            group={k:str(g.get(k,""))[:512] for k in ("name","path","id")}
            section=g.get("section")
            if isinstance(section,dict) and isinstance(section.get("name"),str) and all(isinstance(section.get(k),int) for k in ("rank","pos")):
                group["section"]=dict(name=section["name"][:120],rank=section["rank"],pos=section["pos"])
            groups.append(group)
        db.execute("UPDATE desktop SET folders=? WHERE slot=1",(json.dumps(groups),))
    catalog=f.get("threads")
    if catalog is not None:
        items=[{k:str(t[k])[:240] for k in ("id","name","updated","status")}|{"root":t["root"],"group":t.get("group"),"model":t.get("model"),"pinned":bool(t.get("pinned")),"effort":t.get("effort"),"speedPreference":t.get("speedPreference"),"unread":bool(t.get("unread")),"desktop":bool(t.get("desktop")),"archived":bool(t.get("archived"))} for t in catalog if (local_path(t.get("root","")) if roots==["*"] else t.get("root") in roots)]
        db.execute("UPDATE desktop SET catalog=? WHERE slot=1",(json.dumps(items,ensure_ascii=False),))
    db.execute("UPDATE desktop SET seen=? WHERE slot=1",(time.time(),))
    live=f.get("live") or {}
    if live.get("job") and live.get("job")==f.get("accepted") and live.get("turn") and live.get("thread"):
        root=live.get("root","")
        if local_path(root) and (roots==["*"] or root in roots):
            db.execute("""update jobs set root=?,thread=?,turn=?,can_steer='yes' where device=? and id=? and state='working'
                    and (thread='' or thread=?) and (root=? or root=':recent')""",
                    (root,live["thread"],live["turn"],key,live["job"],live["thread"],root))
            acknowledge(db,live["job"],live.get("ack"))
    answer=f.get("result")
    if answer:
        j=db.execute("SELECT * FROM jobs WHERE id=? AND device=?",(answer["id"],key)).fetchone()
        require(j,"api.task_missing")
        if j["state"] in ("working","stopping","queued","syncing"):
            acknowledge(db,j["id"],answer.get("ack"))
            db.execute("update followups set state='missed' where job=? and state='pending' and (kind='steer' or ?!='done')",(j["id"],answer["state"]))
            if j["root"]==":recent" and local_path(answer.get("root","")):
                db.execute("update jobs set root=? where id=?",(answer["root"],j["id"]))
            state=answer["state"]
            require(state in ("done","failed","stopped"),"api.result")
            text=answer["text"]
            db.execute("UPDATE jobs SET thread=?,turn=?,answer=?,state='syncing' WHERE id=?",
                       (answer.get("thread") or j["thread"],answer.get("turn"),text,j["id"]))
            db.commit()
            if j["issue"]:
                try:
                    c=vault("paperclip-codex")
                    pc(c,"issues/"+j["issue"],{"status":{"done":"done","failed":"cancelled","stopped":"cancelled"}[state],"comment":text},j["run"])
                except Exception:
                    # A rejected status transition must not put a finished turn back in progress.
                    print("Paperclip 状态未同步",j["number"],flush=True)
            db.execute("UPDATE jobs SET state=? WHERE id=?",(state,j["id"]))
            if j["kind"]=="history":
                db.execute("DELETE FROM jobs WHERE device=? AND kind='history' AND id<>? AND state IN ('done','failed')",(key,j["id"]))
            if j["origin"]=="hermes":
                db.commit()
                threading.Thread(target=notify,args=(text,),daemon=True).start()
        return {"ack":j["id"]}
    j=db.execute("SELECT * FROM jobs WHERE device=? AND state IN ('queued','working','stopping') ORDER BY created LIMIT 1",(key,)).fetchone()
    if not j:
        # Start a queued message only after the previous turn and its receipt have closed.
        q=db.execute("""select f.id,f.prompt,j.root,j.thread,j.model,j.effort,j.speed from followups f join jobs j on f.job=j.id
            where j.device=? and j.state='done' and f.kind='queue' and f.state='pending' order by f.created limit 1""",(key,)).fetchone()
        if q and not db.execute("select 1 from jobs where device=? and state in ('assigning','syncing')",(key,)).fetchone():
            db.execute("update followups set state='dispatched' where id=?",(q["id"],))
            db.commit()
            try:handle(db,"send",dict(q))
            except Problem:
                db.execute("update followups set state='missed' where id=?",(q["id"],))
        return {"online":True}
    if j["state"] in ("working","stopping") and not f.get("accepted"):
        # A new client process cannot safely replay an already accepted turn.
        if j["kind"] in ("read","history"):
            db.execute("UPDATE jobs SET state='queued' WHERE id=?",(j["id"],))
        else:
            db.execute("UPDATE jobs SET state='failed',answer='本机程序已重启，未重复派单。请核对原会话。' WHERE id=?",(j["id"],))
        return {"online":True}
    if j["state"]=="queued":
        if f.get("accepted")==j["id"]:
            db.execute("UPDATE jobs SET state='working' WHERE id=?",(j["id"],))
            return {"busy":j["id"]}
        project=next((g["id"] for g in (json.loads(d["folders"]) or []) if g["path"]==j["root"]),None)
        return {"job":{k:j[k] for k in ("id","root","thread","prompt","kind","model","effort","speed")}|{"project":project}}
    if j["state"]=="working" and j["can_steer"]:
        message=db.execute("select id,prompt from followups where job=? and kind='steer' and state='pending' order by created limit 1",(j["id"],)).fetchone()
        if message:return {"busy":j["id"],"steer":dict(message)}
    return {"stop":j["id"]} if j["state"]=="stopping" else {"busy":j["id"]}


def acknowledge(db,job,ack):
    if ack and ack.get("id"):
        db.execute("update followups set state=? where id=? and job=? and state='pending' and kind='steer'",("accepted" if ack.get("ok") else "missed",ack["id"],job))

