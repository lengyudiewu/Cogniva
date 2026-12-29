"""Desktop binding and links to native Paperclip issues. Shared by UI and Hermes."""
import ntpath, re, hashlib, json, secrets, time, uuid
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler
from locker import vault, team_key
import public_site

class Problem(Exception):pass

def require(condition,message):
    if not condition:raise Problem(message)

def init(db):
    report_schema(db)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS desktop(
      slot INTEGER PRIMARY KEY, fingerprint TEXT, machine TEXT, roots TEXT, seen REAL, catalog TEXT, code TEXT);
    CREATE TABLE IF NOT EXISTS jobs(
      id TEXT PRIMARY KEY, device TEXT, root TEXT, thread TEXT, kind TEXT, prompt TEXT, state TEXT,
      created REAL, issue TEXT, number TEXT, run TEXT, answer TEXT, turn TEXT, origin TEXT);
    """)
    db.execute("CREATE TABLE IF NOT EXISTS followups(id TEXT PRIMARY KEY,job TEXT,kind TEXT,prompt TEXT,state TEXT,created REAL)")
    db.execute("""CREATE TABLE IF NOT EXISTS job_receipts(
        job TEXT PRIMARY KEY, terminal TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        retry REAL NOT NULL DEFAULT 0, verify_only INTEGER NOT NULL DEFAULT 0)""")
    additions=[
        ("desktop","endpoint",""),("desktop","mode",""),("desktop","team",""),
        ("desktop","feed",""),("desktop","feed_status",""),("desktop","models","[]"),
        ("jobs","model",""),("desktop","folders","null"),("jobs","can_steer",""),
        ("desktop","choices","[]"),("jobs","effort",""),("jobs","speed",""),
        ("jobs","unconfirmed",""),("jobs","request_id",""),("jobs","request_hash",""),
        ("jobs","receipt_hash",""),("desktop","defaultModel",""),("desktop","catalogStale",""),
        ("desktop","memory_version",""),("desktop","memory",""),("desktop","memory_status",""),
        ("desktop","memory_fingerprint",""),("desktop","history_generation",""),("desktop","history_complete",""),
    ]
    for table,column,default in additions:
        if not any(row[1]==column for row in db.execute("PRAGMA table_info("+table+")")):
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")

    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS jobs_request ON jobs(request_id) WHERE request_id!=''")
    db.execute("CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state,created)")
    db.execute("CREATE INDEX IF NOT EXISTS jobs_issue ON jobs(issue) WHERE issue IS NOT NULL")
    db.execute("CREATE INDEX IF NOT EXISTS followups_open ON followups(job) WHERE state='pending'")
    recover(db)
    db.commit()

def recover(db):
    # No receipt to replay after a crash. A later native wake may identify
    # the issue, but must never start work after we report it as uncertain.
    db.execute("""UPDATE jobs SET state='failed',unconfirmed='assignment'
        WHERE state='assigning' AND coalesce(created,0)<?""",(time.time()-90,))
    db.execute("""UPDATE jobs SET state='failed',unconfirmed='legacy'
        WHERE state='syncing' AND coalesce(created,0)<? AND NOT EXISTS
        (SELECT 1 FROM job_receipts WHERE job=jobs.id)""",(time.time()-3600,))
    db.execute("""UPDATE followups SET state='missed' WHERE state='pending'
        AND job IN (SELECT id FROM jobs WHERE state IN ('failed','stopped'))""")

def remote_enabled():
    return not public_site.ENABLED or public_site.secure()

def device(db,slot=1):
    return db.execute("SELECT * FROM desktop WHERE slot=?",(slot,)).fetchone()

def moved(d):
    return public_site.ENABLED and d["endpoint"]!=public_site.origin()

def recent(d):
    return d and d["seen"] and time.time()-d["seen"]<14 and not moved(d)

MEMORY_STATES=("off","setup","ready","error","trust")

def memory_device(db,secret):
    if not remote_enabled() or not isinstance(secret,str) or not re.fullmatch("[0-9a-f]{64}",secret):
        return None
    d=device(db)
    if not d or moved(d) or not d["memory"]:return None
    fingerprint=d["memory_fingerprint"]
    if secrets.compare_digest(hashlib.sha256(secret.encode()).hexdigest(),fingerprint):
        return d
    return None

def memory_model(db):
    import knowledge
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='studio' AND type='table'").fetchone():
        return False
    return bool(knowledge.settings(db)["model"])

def memory_view(d,model):
    import archive
    enabled=bool(d["memory"])
    history=bool(model and archive.history_generation(d))
    status=d["memory_status"] or "setup"
    if not model:status="error"
    return dict(memoryAvailable=d["memory_version"]=="1",memory=enabled,
                historyImport=history,historyBlocked=json.loads(d["feed_status"] or "{}").get("blocked",0) if history else 0,
                historyImported=bool(d["history_complete"]),
                memoryStatus=status if enabled else "off")

def set_memory(db,d,f):
    import archive
    memory,history=f.get("memory","0"),f.get("historyImport","0")
    require(memory in ("0","1") and history in ("0","1") and (history=="0" or memory=="1"),"api.invalid")
    require(memory=="0" or d["memory_version"]=="1" and not moved(d),"api.device_changed")
    generation=""
    if history=="1":require(json.loads(d["roots"])==["*"],"api.scope")
    if memory=="1":require(memory_model(db),"api.knowledge_model")
    if history=="1" and not d["history_complete"]:
        try:generation=archive.start_history()
        except archive.Issue as exc:raise Problem(str(exc)) from None
    enabled="yes" if memory=="1" else ""
    db.execute("""UPDATE desktop SET memory=?, history_generation=?,
        memory_status=CASE WHEN memory=? THEN memory_status ELSE '' END,
        feed_status=CASE WHEN memory=? THEN feed_status ELSE '' END,
        feed=CASE WHEN ?='yes' THEN '' ELSE feed END WHERE slot=?""",
        (enabled,generation,enabled,enabled,enabled,d["slot"]))

def local_path(path):
    drive, tail=ntpath.splitdrive(path)
    return len(drive)==2 and drive[0].isascii() and drive[0].isalpha() and drive[1]==":" and tail.startswith(("\\","/")) and ":" not in tail

def avatar_id(d):
    # The pairing fingerprint itself never leaves the service.
    return "codex:"+hashlib.sha256(("avatar:"+d["fingerprint"]).encode()).hexdigest()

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
    mode=json.loads(d["mode"]) if "mode" in d.keys() and d["mode"] else None
    return dict(readOnly=mode,team=machine and "team" in d.keys() and d["team"]=="yes",machine=d["machine"],projects=[g["path"] for g in groups],groups=groups,
                defaultModel=d["defaultModel"] if "defaultModel" in d.keys() else "",
                catalogStale=bool("catalogStale" in d.keys() and d["catalogStale"]),
                allProjects=machine,online=bool(recent(d)),code=d["code"],threads=threads,models=json.loads(d["models"]),choices=json.loads(d["choices"]) if "choices" in d.keys() else [])

def listing(db):
    d=device(db)
    if not d:return []
    job=db.execute("SELECT CASE WHEN origin='team' THEN '' ELSE prompt END FROM jobs WHERE device=? AND state NOT IN ('done','failed','stopped') ORDER BY created LIMIT 1",(d["fingerprint"],)).fetchone()
    return [dict(name="Codex",platform="本地",task=job[0][:120] if job else d["machine"],
                 status="offline" if not recent(d) else "busy" if job else "idle")]

def snapshot(db,private=True):
    d=device(db)
    pending=device(db,2)
    out={"device":public(d) if d else None,"tasks":[]}
    if private:
        model=memory_model(db)
        out["memoryModel"]=model
        if d:out["device"].update(memory_view(d,model))
    if d:
        out["device"]["busy"]=bool(db.execute("""SELECT 1 FROM jobs j WHERE device=? AND
                (state NOT IN ('done','failed','stopped') OR EXISTS
                (SELECT 1 FROM followups WHERE job=j.id AND state='pending')) LIMIT 1""",(d["fingerprint"],)).fetchone())
    if d and moved(d):
        out["device"].update(reconnect=True,endpoint=public_site.origin(),online=False)
    if d and private:out["device"]["avatarId"]=avatar_id(d)
    if d and not private:out["device"].pop("code")
    if private and recent(pending):
        out["request"]={k:v for k,v in public(pending).items() if k!="threads"}
        out["request"].update(memory_view(pending,model))
    if d:
        rows=db.execute(TASKS+""" WHERE device=? AND coalesce(origin,'web')!='team'
                AND (kind!='history' OR (? AND state NOT IN ('done','failed','stopped')))
                ORDER BY created DESC LIMIT 80""",(d["fingerprint"],private))
        out["tasks"]=[task_view(r,private) for r in rows]
        by_id={t["id"]:t for t in out["tasks"]}
        if by_id:
            marks=",".join("?" for _ in by_id)
            for x in db.execute(f"""SELECT id,job,kind,prompt,state FROM followups
                    WHERE job IN ({marks}) AND state!='dispatched' ORDER BY created""",tuple(by_id)):
                by_id[x["job"]]["followups"].append(dict(x))
    return out

TASKS="""SELECT id,root,thread,kind,prompt,state,created,number,answer,turn,model,effort,speed,
        can_steer,unconfirmed,request_id,EXISTS(SELECT 1 FROM job_receipts WHERE job=jobs.id) AS saved FROM jobs"""

def task_view(row,private=False):
    t=dict(row)
    request=t.pop("request_id")
    if private and request:t["requestId"]=str(uuid.UUID(request))
    saved=t.pop("saved")
    t.update(followups=[],canReconcile=bool(t["unconfirmed"] and (saved or t["unconfirmed"]=="assignment" and t["number"])),
             reason=t["unconfirmed"],unconfirmed=bool(t["unconfirmed"]))
    return t

def pc(c,path,data=None,run=None,*,method=None):
    headers={"Authorization":"Bearer "+c["token"],"Content-Type":"application/json"}
    if run:headers["X-Paperclip-Run-Id"]=run
    req=Request("http://paperclip:3100/api/"+path, None if data is None else json.dumps(data).encode(),headers,
                method=method or ("PATCH" if run else "POST" if data else "GET"))
    with build_opener(ProxyHandler({})).open(req,timeout=12) as f:return json.load(f)

def assign(c,agent,prompt,suffix="",*,parent=None,run=None,request_id=None):
    intent=request_id or uuid.uuid4().hex
    fields=dict(title=prompt.splitlines()[0][:96]+suffix,description=prompt,status="todo",
                assigneeAgentId=agent,allowDuplicate=True,idempotencyKey="dispatch-"+intent)
    if parent:fields["parentId"]=parent
    if suffix and request_id:
        fields["assigneeAdapterOverrides"]=dict(adapterConfig=dict(payloadTemplate=dict(cognivaDirect=intent)))
    path="companies/"+c["company"]+"/issues"
    issue=pc(c,path,fields,run,method="POST") if run else pc(c,path,fields)
    # team.execute additionally verifies that this was a reserved retry.
    replay=intent.startswith("team-") and issue.get("deduplicationReason")=="idempotency_key"
    require((not issue.get("deduplicated") or replay) and issue.get("id") and issue.get("identifier")
            and not issue.get("deletedAt")
            and issue.get("companyId")==c["company"] and issue.get("assigneeAgentId")==agent
            and issue.get("createdByAgentId")==c["agent"] and issue.get("parentId")==parent
            and issue.get("description",prompt)==prompt and not issue.get("hiddenAt"),"api.paperclip_task")
    return issue

def stop(db,key,jid):
    db.execute("BEGIN IMMEDIATE")
    j=db.execute("""SELECT * FROM jobs WHERE id=? AND device=? AND coalesce(origin,'web')!='team'
                    AND state IN ('assigning','queued','working')""",(jid,key)).fetchone()
    require(j,"api.inactive_task")
    db.execute("UPDATE followups SET state='missed' WHERE job=? AND state='pending'",(jid,))
    if j["state"]=="working":
        db.execute("UPDATE jobs SET state='stopping' WHERE id=?",(jid,))
    elif j["state"]=="queued" and j["run"] and j["issue"]:
        db.execute("UPDATE jobs SET state='syncing',answer='发送前已取消' WHERE id=?",(jid,))
        db.execute("INSERT INTO job_receipts(job,terminal) VALUES(?,'stopped')",(jid,))
    else:
        db.execute("UPDATE jobs SET state='stopped',answer='发送前已取消' WHERE id=?",(jid,))
    return {"ok":True}

def handle(db,action,f,origin="web",*,followup=None):
    if not remote_enabled():
        if action=="status":return {"device":None,"tasks":[],"memoryModel":memory_model(db)}
        raise Problem("api.member_https")
    checking="checkOnly" in f
    if checking:
        require(action=="send" and origin=="web" and f["checkOnly"]=="1","api.invalid")
        require(f.get("requestId"),"api.paperclip_task")
    if action=="status":return snapshot(db,origin=="web")
    if action=="approve" and origin=="web":
        db.execute("BEGIN IMMEDIATE")
        p=device(db,2)
        require(recent(p) and p["code"]==f.get("code"),"api.pairing_expired")
        require(not device(db),"api.disconnect")
        set_memory(db,p,f)
        db.execute("UPDATE desktop SET slot=1 WHERE slot=2")
        return snapshot(db)
    if action=="memory" and origin=="web":
        db.execute("BEGIN IMMEDIATE")
        d=device(db)
        require(d and d["code"] and f.get("code")==d["code"],"api.device_changed")
        set_memory(db,d,f)
        return snapshot(db)
    if action=="forget" and origin=="web":
        db.execute("BEGIN IMMEDIATE")
        d=device(db)
        require(d and d["code"] and f.get("code")==d["code"],"api.device_changed")
        key=d["fingerprint"]
        if f.get("abandon")=="1":
            require(not recent(d),"api.wait_task")
            db.execute("""UPDATE jobs SET state='failed',unconfirmed='disconnected'
                       WHERE device=? AND state NOT IN ('done','failed','stopped')""",(key,))
            db.execute("""UPDATE followups SET state='missed' WHERE state='pending'
                       AND job IN (SELECT id FROM jobs WHERE device=?)""",(key,))
        require(not db.execute("SELECT 1 FROM jobs WHERE device=? AND state NOT IN ('done','failed','stopped')",(key,)).fetchone(),"api.wait_task")
        require(not db.execute("""SELECT 1 FROM followups f JOIN jobs j ON f.job=j.id
                WHERE j.device=? AND f.state='pending'""",(key,)).fetchone(),"api.wait_task")
        db.execute("DELETE FROM desktop WHERE slot=1 AND fingerprint=? AND code=?",(key,f["code"]))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='resource_references'").fetchone():
            import resources,studio
            resources.bind(db,studio.avatar_slot(avatar_id(d)),None)
        return {}
    d=device(db)
    require(d,"api.local")
    key=d["fingerprint"]
    require("code" not in f or f["code"]==d["code"],"api.device_changed")
    if action=="result" and origin=="hermes":
        jid=f.get("id")
        require(isinstance(jid,str) and jid.strip(),"api.task_missing")
        rows=db.execute(TASKS+""" WHERE device=? AND kind IN ('read','send')
                AND coalesce(origin,'web')!='team' AND (id=? OR number=?) LIMIT 2""",(key,jid,jid)).fetchall()
        require(len(rows)==1,"api.task_missing")
        task=task_view(rows[0])
        if task["state"]=="done" and task["answer"] is None:task["archivedLocally"]=True
        return task
    if action=="reconcile" and origin=="web":
        return reconcile(db,key,f.get("id"))
    if action=="default-model" and origin=="web":
        db.execute("BEGIN IMMEDIATE")
        current=device(db)
        require(current and current["code"]==d["code"],"api.device_changed")
        model=f.get("model")
        require(model=="" or recent(current) and not current["catalogStale"]
                and isinstance(model,str) and model in json.loads(current["models"]),"api.models_changed")
        db.execute("UPDATE desktop SET defaultModel=? WHERE slot=1",(model,))
        return {"defaultModel":model}
    if action=="cancel-followup" and origin=="web":
        require(db.execute("""UPDATE followups SET state='missed' WHERE id=? AND state='pending' AND kind='queue'
                AND job IN (SELECT id FROM jobs WHERE device=? AND coalesce(origin,'web')!='team')""",
                (f.get("id"),key)).rowcount,"api.inactive_task")
        return {"ok":True}
    if action=="followup" and origin=="web":
        mode=f.get("mode")
        text=f.get("prompt","").strip()
        require(mode in ("queue","steer") and 0<len(text)<=16000 and recent(d),"api.connection")
        db.execute("BEGIN IMMEDIATE")
        j=db.execute("select * from jobs where device=? and id=? and kind='send' and state='working' and coalesce(origin,'web')!='team'",(key,f.get("id"))).fetchone()
        require(j and j["can_steer"] and j["thread"],"api.inactive_turn")
        require(not db.execute("select 1 from followups where job=? and state='pending' and kind=?",(j["id"],mode)).fetchone(),"api.pending")
        db.execute("insert into followups values(?,?,?,?,?,?)",(str(uuid.uuid4()),j["id"],mode,text,"pending",time.time()))
        return {"ok":True}
    if action=="stop":return stop(db,key,f.get("id"))
    if origin=="web" and action=="history-result":
        row=db.execute("SELECT state,answer FROM jobs WHERE id=? AND device=? AND kind='history'",(f.get("id"),key)).fetchone()
        require(row,"api.expired_history")
        return dict(row)
    require(action in ("send","read") or action=="history" and origin=="web","api.action")
    # The stdio bridge has no authenticated, stable inbound message ID.
    # Model parameters cannot stand in for a web dispatch receipt.
    require(origin=="web" or "requestId" not in f,"api.invalid")
    if not checking:db.execute("BEGIN IMMEDIATE")
    current=device(db)
    require(current and current["code"]==d["code"] and current["fingerprint"]==key,"api.device_changed")
    d=current
    request_id=request_hash=""
    if action=="send" and f.get("requestId"):
        try:request_id=uuid.UUID(f["requestId"]).hex
        except (TypeError,AttributeError,ValueError):raise Problem("api.invalid") from None
        intent=[origin,d["code"]]+[f.get(k,"") for k in ("root","thread","prompt","model","effort","speed")]
        request_hash=hashlib.sha256(json.dumps(intent).encode()).hexdigest()
        old=db.execute("""SELECT id,number,device,request_hash,unconfirmed FROM jobs
                          WHERE request_id=? AND request_id!=''""",(request_id,)).fetchone()
        if old:
            require(old["device"]==key and old["request_hash"]==request_hash,"api.invalid")
            require(not old["unconfirmed"] and old["number"],"api.paperclip_task")
            return {"id":old["id"],"number":old["number"]}
    # A failed first hop may have left no row at all. A check never dispatches.
    require(not checking,"api.paperclip_task")
    require(recent(d),"api.offline")
    root,tid,prompt=f.get("root",""),f.get("thread",""),f.get("prompt","").strip()
    roots=json.loads(d["roots"])
    if not root and not tid and action=="send" and len(roots)==1 and roots!=["*"]:root=roots[0]
    require((local_path(root) or root==":recent" and not tid and action=="send" and origin=="web") if roots==["*"] else root in roots,"api.path")
    if tid:
        if action in ("send","history"):
            require(not any(t["id"]==tid and t.get("archived") for t in json.loads(d["catalog"])),"api.archived")
        require(any(x["id"]==tid and x["root"]==root for x in json.loads(d["catalog"])) or
                db.execute("SELECT 1 FROM jobs WHERE device=? AND root=? AND thread=?",(key,root,tid)).fetchone(),"api.chat_select")
    require((action in ("read","history") and tid) or (action=="send" and 0<len(prompt)<=16000),"api.task_length")
    model=f.get("model","") if action=="send" else ""
    if action=="send" and not tid and not model:model=d["defaultModel"]
    require(not d["catalogStale"] or not (tid or model or f.get("effort") or f.get("speed")),"api.connection")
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
    recover(db)
    require(not db.execute("SELECT 1 FROM jobs WHERE device=? AND state NOT IN ('done','failed','stopped')",(key,)).fetchone(),"api.busy")
    if followup:
        require(db.execute("""UPDATE followups SET state='dispatched' WHERE id=? AND state='pending'
            AND job IN (SELECT id FROM jobs WHERE device=? AND state='done')""",(followup,key)).rowcount,"api.pending")
    db.execute("INSERT INTO jobs(id,device,root,thread,kind,prompt,state,created,origin,model,effort,speed,request_id,request_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (jid,key,root,tid,action,prompt,"assigning" if action=="send" else "queued",time.time(),origin,model,effort,speed,request_id,request_hash))
    if origin=="hermes":
        import delivery
        delivery.reserve(db,"codex-"+jid,delivery.reply_address(db) if hasattr(delivery,"reply_address") else "")
    db.commit()
    if action in ("read","history"):return {"id":jid}
    try:
        c=vault("paperclip-codex")
        issuer=vault("paperclip-hermes") if origin=="hermes" else c
        issue=assign(issuer,c["agent"],prompt," · "+jid[:8],request_id=jid)
        db.execute("BEGIN IMMEDIATE")
        require(not db.execute("SELECT 1 FROM jobs WHERE issue=? AND id<>?",(issue["id"],jid)).fetchone(),"api.paperclip_task")
        db.execute("UPDATE jobs SET issue=?,number=? WHERE id=? AND issue IS NULL",(issue["id"],issue["identifier"],jid))
        return {"id":jid,"number":issue["identifier"]}
    except Exception:
        db.rollback()
        db.execute("""UPDATE jobs SET state='failed',unconfirmed='assignment'
                    WHERE id=? AND state='assigning'""",(jid,))
        db.commit()
        raise Problem("api.paperclip_task") from None

def report_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS report_tasks(
        issue TEXT PRIMARY KEY, occurrence TEXT NOT NULL, agent TEXT NOT NULL,
        model TEXT NOT NULL, contributor INTEGER NOT NULL, UNIQUE(occurrence))""")


def team_models(d):
    if not recent(d) or d["catalogStale"] or d["team"]!="yes" or json.loads(d["roots"])!=["*"]:return []
    names=json.loads(d["models"])
    return list(dict.fromkeys(m["name"] for m in json.loads(d["choices"])
                if m.get("name") in names and m["name"].strip()==m["name"] and m["name"].isprintable()))

def wake(db,run):
    # Hold the native HTTP adapter run while the outbound desktop processes its issue.
    if not run or not remote_enabled():return
    run=str(uuid.UUID(run))
    c=vault("paperclip-codex")
    heartbeat=pc(c,"heartbeat-runs/"+run)
    if heartbeat.get("companyId")!=c["company"] or heartbeat.get("agentId")!=c["agent"]:return
    uid=heartbeat.get("nativeIssueId") or (heartbeat.get("contextSnapshot") or {}).get("issueId")
    if not uid:return
    uid=str(uuid.UUID(uid))
    path="issues/"+uid
    issue=pc(c,path)
    if (issue.get("checkoutRunId")!=run or issue.get("companyId")!=c["company"]
        or issue.get("assigneeAgentId")!=c["agent"] or issue.get("status")!="in_progress"):return
    # POST can wake us before its response is committed. Only the exact
    # returned issue ID authorizes execution. A marker cannot grant a model.
    overrides=issue.get("assigneeAdapterOverrides") or {}
    template=(overrides.get("adapterConfig") or {}).get("payloadTemplate")
    marker=template.get("cognivaReport") if isinstance(template,dict) else None
    if isinstance(marker,str) and marker:
        for _ in range(52):
            waiting=db.execute("""SELECT 1 FROM occurrences
                WHERE id=? AND state='working' AND issue IS NULL""",(marker,)).fetchone()
            if not waiting:break
            time.sleep(.25)
    direct=template.get("cognivaDirect") if isinstance(template,dict) else None
    personal=bool(direct or re.search(r" · [0-9a-f]{8}$",issue.get("title") or ""))
    # Markers prevent a fallback to team work. They are never grants to start.
    for _ in range(60 if personal else 1):
        known=db.execute("SELECT * FROM jobs WHERE issue=?",(uid,)).fetchall()
        if known or not personal or not db.execute(
                "SELECT 1 FROM jobs WHERE state='assigning' AND issue IS NULL").fetchone():break
        time.sleep(.25)
    sender=issue.get("createdByAgentId")
    if len(known)>1:return
    if known and known[0]["unconfirmed"]=="assignment":
        pc(c,path,{"status":"blocked","comment":"Direct assignment expired. Check the original task."},run)
        return
    if not known and personal:
        if isinstance(direct,str):
            local=db.execute("SELECT * FROM jobs WHERE id=? AND issue IS NULL",(direct,)).fetchone()
            if (local and local["origin"] in ("web","hermes") and issue.get("id")==uid
                    and issue.get("identifier") and issue.get("description")==local["prompt"]
                    and issue.get("title")==local["prompt"].splitlines()[0][:96]+" · "+direct[:8]
                    and sender==(c if local["origin"]=="web" else vault("paperclip-hermes"))["agent"]):
                db.execute("""UPDATE jobs SET issue=?,number=? WHERE id=? AND issue IS NULL
                              AND state IN ('failed','stopped')""",(uid,issue["identifier"],direct))
                db.commit()
        pc(c,path,{"status":"blocked","comment":"Direct assignment not confirmed. Check the original task."},run)
        return
    if known:
        job=known[0]
        if job["state"] not in ("assigning","stopped") or job["run"]:return
        if (issue.get("id")!=uid or issue.get("identifier")!=job["number"] or issue.get("hiddenAt")
                or direct and direct!=job["id"] or job["prompt"]!=issue.get("description")):return
        db.execute("BEGIN IMMEDIATE")
        d=device(db)
        if not d or d["fingerprint"]!=job["device"]:
            db.rollback()
            return
        if not db.execute("""UPDATE jobs SET run=?,state='queued' WHERE id=? AND state='assigning'
                            AND issue=? AND run IS NULL""",(run,job["id"],uid)).rowcount:
            if not db.execute("""UPDATE jobs SET run=?,state='syncing' WHERE id=? AND state='stopped'
                                AND run IS NULL""",(run,job["id"])).rowcount:
                db.rollback()
                return
            db.execute("INSERT INTO job_receipts(job,terminal) VALUES(?,'stopped')",(job["id"],))
    else:
        import team
        # Membership can involve multiple providers. No write lock while waiting.
        before=device(db)
        if not sender or sender==c["agent"] or not any(m["id"]==sender for m in team.members(db)):return
        db.commit()
        report=db.execute("SELECT 1 FROM report_tasks WHERE issue=?",(uid,)).fetchone()
        hermes=vault("paperclip-hermes")["agent"] if report else None
        prompt=(issue.get("description") or issue["title"]).strip()
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM jobs WHERE issue=?",(uid,)).fetchone():
            db.rollback()
            return
        d=device(db)
        binding=db.execute("SELECT * FROM report_tasks WHERE issue=?",(uid,)).fetchone()
        model=""
        if binding:
            active=db.execute("""SELECT 1 FROM occurrences WHERE id=? AND issue=?
                AND state IN ('working','assigned','blocked','in_review')""",(binding["occurrence"],uid)).fetchone()
            if (active and binding["agent"]==c["agent"] and sender==hermes
                    and binding["model"] in team_models(d)):
                model=binding["model"]
        if ((binding or marker) and not model or issue.get("hiddenAt") or issue.get("id")!=uid
            or not before or not recent(d) or d["code"]!=before["code"] or d["team"]!="yes"
            or json.loads(d["roots"])!=["*"] or not 0<len(prompt)<=16000 or
            db.execute("SELECT 1 FROM jobs WHERE state NOT IN ('done','failed','stopped')").fetchone()):
            db.rollback()
            pc(c,path,{"status":"blocked","comment":"Codex unavailable for a new independent session."},run)
            return
        job={"id":uuid.uuid4().hex}
        db.execute("""INSERT INTO jobs(id,device,root,thread,kind,prompt,state,created,origin,issue,number,run,model)
            VALUES(?, ?,':recent','','send',?,'queued',?,'team',?,?,?,?)""",
            (job["id"],d["fingerprint"],prompt,time.time(),uid,issue["identifier"],run,model))
    db.commit()
    deadline=time.monotonic()+3500
    while time.monotonic()<deadline:
        state=db.execute("SELECT state FROM jobs WHERE id=?",(job["id"],)).fetchone()[0]
        if state in ("done","failed","stopped"):return
        if state=="syncing" and db.execute("SELECT 1 FROM job_receipts WHERE job=? AND retry<=?",
                                          (job["id"],time.time())).fetchone():
            settle(db,job["id"])
        time.sleep(.6)
    db.execute("UPDATE jobs SET state='failed',unconfirmed='checkout' WHERE id=? AND state='queued'",(job["id"],))

def same_issue(c,j,issue):
    return (issue.get("id")==j["issue"] and issue.get("companyId")==c["company"]
            and issue.get("assigneeAgentId")==c["agent"] and issue.get("identifier")==j["number"]
            and not issue.get("hiddenAt") and not issue.get("deletedAt"))

def sync_issue(j,terminal):
    # Never create another issue. A lost PATCH response may already have committed.
    c=vault("paperclip-codex")
    path="issues/"+j["issue"]
    status="done" if terminal=="done" else "cancelled"
    def matches(comment):
        return (comment and not comment.get("deletedAt") and comment.get("issueId")==j["issue"]
                and comment.get("companyId")==c["company"] and comment.get("authorAgentId")==c["agent"]
                and comment.get("createdByRunId")==j["run"] and comment.get("body")==j["answer"])
    issue=pc(c,path)
    if not same_issue(c,j,issue):return False
    if (not j["verify_only"] and issue.get("status")=="in_progress"
            and j["run"] and issue.get("checkoutRunId")==j["run"]):
        issue=pc(c,path,{"status":status,"comment":j["answer"]},j["run"])
        if not same_issue(c,j,issue):return False
        if issue.get("status")==status and matches(issue.get("comment")):return True
    if issue.get("status")!=status:return False
    for limit in (20,200):
        comments=pc(c,path+f"/comments?order=desc&limit={limit}")
        if any(matches(m) for m in comments):return True
        if len(comments)<limit:break
    return False

def reconcile(db,key,jid):
    # A manual check never creates, resumes or closes an issue.
    j=db.execute("""SELECT j.*,r.terminal,1 AS verify_only FROM jobs j
                    LEFT JOIN job_receipts r ON r.job=j.id WHERE j.id=? AND j.device=?
                    AND j.unconfirmed!='' AND j.issue IS NOT NULL AND coalesce(j.origin,'web')!='team'""",
                 (jid,key)).fetchone()
    require(j,"api.task_missing")
    try:
        if j["terminal"]:
            confirmed=sync_issue(j,j["terminal"])
        else:
            c=vault("paperclip-codex")
            issue=pc(c,"issues/"+j["issue"])
            confirmed=(same_issue(c,j,issue) and not j["run"] and
                       (issue.get("status")=="cancelled" or
                        j["unconfirmed"]=="assignment" and issue.get("status")=="blocked"))
    except Exception:raise Problem("api.connection") from None
    if confirmed:
        terminal=j["terminal"]
        if not terminal:terminal="stopped" if issue.get("status")=="cancelled" else "failed"
        changed=db.execute("""UPDATE jobs SET state=?,unconfirmed='' WHERE id=? AND unconfirmed=?
                    AND device=(SELECT fingerprint FROM desktop WHERE slot=1)""",
                    (terminal,jid,j["unconfirmed"])).rowcount
        if changed:db.execute("DELETE FROM job_receipts WHERE job=?",(jid,))
        return {"confirmed":bool(changed)}
    return {"confirmed":False}

def settle(db,jid):
    # A wake and a device retry can race. Claim only the saved result, releasing
    # the SQLite write lock before network I/O. Expiry recovers an interrupted writer.
    now=time.time()
    lease=now+90
    claimed=db.execute("""UPDATE job_receipts SET retry=?,attempts=attempts+1 WHERE job=? AND retry<=?
        AND EXISTS(SELECT 1 FROM jobs WHERE id=? AND state='syncing')""",(lease,jid,now,jid)).rowcount
    db.commit()
    pending={"syncing":jid}
    if not claimed:return pending
    j=db.execute("""SELECT j.*,r.terminal,r.attempts,r.verify_only FROM jobs j JOIN job_receipts r ON r.job=j.id
                    WHERE j.id=?""",(jid,)).fetchone()
    verify_only=j["verify_only"]
    try:confirmed=sync_issue(j,j["terminal"])
    except HTTPError as exc:
        confirmed=False
        if 400<=exc.code<500 and exc.code not in (408,429):verify_only=1
    except Exception:
        confirmed=False
    db.execute("BEGIN IMMEDIATE")
    current=db.execute("""SELECT 1 FROM jobs j JOIN job_receipts r ON j.id=r.job
            WHERE j.id=? AND r.retry=? AND j.state='syncing'""",(jid,lease)).fetchone()
    if not current:
        db.rollback()
        return pending
    if not confirmed and j["attempts"]>=8:
        db.execute("UPDATE job_receipts SET verify_only=1 WHERE job=?",(jid,))
        db.execute("UPDATE jobs SET state='failed',unconfirmed='receipt' WHERE id=?",(jid,))
        db.execute("UPDATE followups SET state='missed' WHERE job=? AND state='pending'",(jid,))
        db.commit()
        return {"held":jid}
    if not confirmed:
        delay=min(60,2**min(j["attempts"],6))
        db.execute("UPDATE job_receipts SET retry=?,verify_only=? WHERE job=? AND retry=?",
                   (time.time()+delay,verify_only,jid,lease))
        db.commit()
        return pending
    if not db.execute("DELETE FROM job_receipts WHERE job=? AND retry=?",(jid,lease)).rowcount:
        db.commit()
        return pending
    db.execute("UPDATE jobs SET state=? WHERE id=? AND state='syncing'",(j["terminal"],jid))
    if j["origin"]=="team":
        db.execute("UPDATE jobs SET prompt='',answer=NULL WHERE id=?",(jid,))
    if j["origin"]=="hermes":
        import delivery
        delivery.finish(db,'codex-'+jid,j["answer"])
    db.commit()
    if j["origin"] in ("web","hermes") and j["terminal"]=="done" and j["kind"]=="send":
        import archive,autolearn
        cfg=autolearn.snapshot(db)
        if cfg.get("autoLearning") and (j["created"] or 0)>=cfg.get("learningSince",float("inf")):
            # Never fetch device history or duplicate an authorized transcript feed.
            feed=db.execute("SELECT feed,memory FROM desktop WHERE slot=1 AND fingerprint=?",(j["device"],)).fetchone()
            if feed and not feed["memory"] and not (feed["feed"] and feed["feed"]==archive.active_generation()) and not db.execute(
                    "SELECT 1 FROM followups WHERE job=? AND kind='steer' AND state='accepted'",(jid,)).fetchone():
                autolearn.submit(db,autolearn.ticket(cfg),"owner","outcome",
                                 "Codex · "+(j["number"] or jid),j["prompt"],j["answer"])
                db.commit()
    return {"ack":jid}

def permissions(f,roots):
    # Legacy devices never declared their sandbox. Do not infer read/write access.
    mode=""
    if "readOnly" in f:
        require(type(f["readOnly"]) is bool and type(f.get("team")) is bool,"api.scope")
        mode=json.dumps(f["readOnly"])
    team=f.get("team",False)
    require(not mode or not team or roots==["*"],"api.scope")
    require(type(team) is bool,"api.scope")
    return mode,"yes" if team and roots==["*"] else ""

def reconnect(db,payload,origin):
    """Prove continuity before the original PC sends any device credentials."""
    import hmac
    require(public_site.ENABLED and public_site.secure() and origin==public_site.origin(),"api.connection")
    nonce=payload.get("nonce") if isinstance(payload,dict) else None
    require(isinstance(nonce,str) and len(nonce)==64 and all(c in "0123456789abcdef" for c in nonce),"api.invalid")
    d=device(db)
    require(d and d["fingerprint"],"api.connection")
    challenge=f"cogniva-reconnect\n{origin}\n{nonce}".encode()
    return {"proof":hmac.new(d["fingerprint"].encode(),challenge,"sha256").hexdigest()}

def report_ready(db,j,d):
    return j["model"] in team_models(d) and db.execute("""SELECT 1 FROM report_tasks t JOIN occurrences o
            ON o.id=t.occurrence AND o.issue=t.issue WHERE t.issue=? AND t.model=?
            AND o.state IN ('working','assigned','blocked','in_review')""",(j["issue"],j["model"])).fetchone()

def check_result(j,answer):
    require(not answer.get("thread") or not j["thread"] or answer["thread"]==j["thread"],"api.chat_select")
    require(not answer.get("turn") or not j["turn"] or answer["turn"]==j["turn"],"api.inactive_turn")
    require(not answer.get("root") or answer["root"]==j["root"] or
            j["root"]==":recent" and local_path(answer["root"]),"api.path")
    if j["kind"]=="send" and answer.get("receiptVersion")==2 and answer.get("state")=="done":
        require(answer.get("thread") and answer.get("turn"),"api.inactive_turn")
    if j["turn"] and (answer.get("state")=="done" or answer.get("ack")):
        require(answer.get("turn")==j["turn"] and answer.get("thread")==j["thread"],"api.inactive_turn")

def poll(db,f,secret,endpoint=""):
    supports_memory=type(f.get("memoryVersion")) is int and f["memoryVersion"]==1
    response=_poll(db,f,secret,endpoint,supports_memory)
    if supports_memory and not response.get("waiting") and not response.get("unbound"):
        d=device(db)
        if d and d["fingerprint"]==hashlib.sha256(secret.encode()).hexdigest():
            import archive
            response.update(memory=bool(d["memory"]),
                            historyImport=bool(archive.history_generation(d) and memory_model(db)))
    return response

def _poll(db,f,secret,endpoint,supports_memory):
    require(remote_enabled(),"api.member_https")
    if public_site.ENABLED:
        require(endpoint==public_site.origin(),"api.connection")
    require(isinstance(secret,str) and len(secret)==64,"api.identity")
    key=hashlib.sha256(secret.encode()).hexdigest()
    memory_fingerprint=f.get("memoryFingerprint")
    fingerprint=(memory_fingerprint if supports_memory and isinstance(memory_fingerprint,str) and memory_fingerprint!=key
                 and re.fullmatch("[0-9a-f]{64}",memory_fingerprint) else "")
    roots=f.get("roots",[])
    require(isinstance(roots,list) and 0<len(roots)<=32 and all(isinstance(x,str) and x for x in roots),"api.missing_project")
    db.execute("BEGIN IMMEDIATE")
    d=device(db)
    if not d or d["fingerprint"]!=key:
        if not f.get("join"):return {"unbound":True}
        p=device(db,2)
        if recent(p) and p["fingerprint"]!=key:return {"waiting":True}
        mode,team=permissions(f,roots)
        machine=f["machine"][:100]
        same=p and not moved(p) and p["fingerprint"]==key and json.loads(p["roots"])==roots and p["machine"]==machine
        version="1" if supports_memory else ""
        unchanged=same and p["mode"]==mode and p["team"]==team and version==p["memory_version"]
        code=p["code"] if unchanged else secrets.token_hex(4)
        db.execute("""REPLACE INTO desktop(slot,fingerprint,machine,roots,seen,catalog,code,mode,team,endpoint,
            memory_version,memory_fingerprint) VALUES(2,?,?,?,?,?,?,?,?,?,?,?)""",
            (key,machine,json.dumps(roots),time.time(),"[]",code,mode,team,endpoint,version,fingerprint))
        return {"waiting":True,"code":code}
    require(json.loads(d["roots"])==roots,"api.scope")
    mode,team=permissions(f,roots)
    require(mode==d["mode"] and team==(d["team"] if roots==["*"] else ""),"api.scope")
    if supports_memory:
        status=f.get("memoryStatus")
        db.execute("""UPDATE desktop SET memory_version='1',
            memory_fingerprint=coalesce(nullif(?,''),memory_fingerprint),
            memory_status=CASE WHEN memory!='' THEN coalesce(?,memory_status) ELSE '' END
            WHERE slot=1""",(fingerprint,status if status in MEMORY_STATES else None))
        if f.get("historyDone") is True and d["memory"] and d["history_generation"] and not moved(d):
            db.execute("UPDATE desktop SET history_generation='',history_complete='yes' WHERE slot=1")
    recover(db)
    if f.get("catalogStale") is True:
        db.execute("UPDATE desktop SET catalogStale='yes' WHERE slot=1")
    elif isinstance(f.get("threads"),list):
        db.execute("UPDATE desktop SET catalogStale='' WHERE slot=1")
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
    db.execute("UPDATE desktop SET seen=?,team=?,endpoint=? WHERE slot=1",(time.time(),team,endpoint))
    # A withdrawn offer can lose its ACK before the worker has any result to resend.
    accepted=f.get("accepted")
    if accepted and f.get("result") is None and db.execute("""SELECT 1 FROM jobs
            WHERE device=? AND id=? AND state IN ('done','failed','stopped')""",(key,accepted)).fetchone():
        return {"ack":accepted}
    live=f.get("live") or {}
    if live.get("job") and live.get("job")==f.get("accepted") and live.get("turn") and live.get("thread"):
        root=live.get("root","")
        if local_path(root) and (roots==["*"] or root in roots):
            matched=db.execute("""update jobs set root=?,thread=?,turn=?,can_steer='yes' where device=? and id=? and state='working'
                    and (thread='' or thread=?) and (root=? or root=':recent') and (turn IS NULL OR turn=?)""",
                    (root,live["thread"],live["turn"],key,live["job"],live["thread"],root,live["turn"]))
            if matched.rowcount:acknowledge(db,live["job"],live.get("ack"))
    answer=f.get("result")
    if not answer:
        syncing=db.execute("SELECT id FROM jobs WHERE device=? AND state='syncing' LIMIT 1",(key,)).fetchone()
        if syncing:return settle(db,syncing[0])
        pending=db.execute("""SELECT id,model,issue FROM jobs WHERE device=? AND state='queued'
            AND origin='team' AND model!=''""",(key,)).fetchone()
        if pending and (mode or pending["id"]!=f.get("accepted")):
            if not report_ready(db,pending,device(db)):
                answer=dict(id=pending["id"],state="failed",text="Selected model unavailable.")
    if answer:
        j=db.execute("SELECT * FROM jobs WHERE id=? AND device=?",(answer["id"],key)).fetchone()
        if not j:return {"held":answer["id"]}
        if j["unconfirmed"]=="legacy" and j["answer"]==answer.get("text") and j["run"] and j["issue"]:
            db.execute("UPDATE jobs SET state='syncing',unconfirmed='' WHERE id=?",(j["id"],))
            j=db.execute("SELECT * FROM jobs WHERE id=?",(j["id"],)).fetchone()
        if j["unconfirmed"]:return {"held":answer["id"]}
        if j["state"] in ("queued","working","stopping","syncing"):check_result(j,answer)
        digest=""
        # A v2 client persists the exact payload before posting. Older clients
        # can reformat retries, so only use their original stored text.
        if j["kind"]=="send" and f.get("result") and (answer.get("receiptVersion")==2 or j["receipt_hash"]):
            digest=hashlib.sha256(json.dumps(answer,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            if j["receipt_hash"] and j["receipt_hash"]!=digest:return {"held":j["id"]}
        if j["state"]=="syncing":
            # Pre-upgrade syncing rows have no saved terminal. Only the original
            # device receipt may supply it, and never replace the stored text.
            if not db.execute("SELECT 1 FROM job_receipts WHERE job=?",(j["id"],)).fetchone():
                require(j["kind"]=="send" and j["run"] and j["issue"] and j["answer"]==answer["text"]
                        and answer["state"] in ("done","failed","stopped"),"api.result")
                db.execute("INSERT INTO job_receipts(job,terminal) VALUES(?,?)",(j["id"],answer["state"]))
                db.execute("UPDATE jobs SET receipt_hash=? WHERE id=?",(digest,j["id"]))
            return settle(db,j["id"])
        require(j["state"]!="assigning","api.inactive_task")
        if j["state"]=="queued" and j["kind"]=="send" and mode and f.get("result"):
            raise Problem("api.inactive_task")
        if j["state"] in ("working","stopping","queued"):
            if j["turn"]:acknowledge(db,j["id"],answer.get("ack"))
            if j["root"]==":recent" and local_path(answer.get("root","")):
                db.execute("update jobs set root=? where id=?",(answer["root"],j["id"]))
            state=answer["state"]
            require(state in ("done","failed","stopped"),"api.result")
            text=answer["text"]
            if (state=="done" and j["kind"]=="send" and j["model"]
                    and (j["origin"]=="team" or answer.get("receiptVersion")==2)
                    and answer.get("actualModel")!=j["model"]):
                state,text="failed","Selected model not confirmed."
            db.execute("update followups set state='missed' where job=? and state='pending' and (kind='steer' or ?!='done')",(j["id"],state))
            if answer.get("usage") and j["kind"]=="send":
                import meter
                meter.record(db,"codex",answer.get("actualModel") or j["model"],answer["usage"],j["id"])
            db.execute("UPDATE jobs SET thread=?,turn=?,answer=?,receipt_hash=?,state='syncing' WHERE id=?",
                       (answer.get("thread") or j["thread"],answer.get("turn") or j["turn"],text,digest,j["id"]))
            if answer.get("oversize") is True:
                db.execute("UPDATE jobs SET state='failed',unconfirmed='oversize' WHERE id=?",(j["id"],))
                db.execute("UPDATE followups SET state='missed' WHERE job=? AND state='pending'",(j["id"],))
                return {"held":j["id"]}
            if j["kind"]=="send":
                require(j["issue"] and j["run"],"api.task_missing")
                db.execute("INSERT INTO job_receipts(job,terminal) VALUES(?,?)",(j["id"],state))
                return settle(db,j["id"])
            db.execute("UPDATE jobs SET state=? WHERE id=?",(state,j["id"]))
            if j["kind"]=="history":
                if state=="done":
                    # Drop the local text cache only once the native thread has both sides of a turn.
                    try:entries=json.loads(text)
                    except ValueError:entries=[]
                    if isinstance(entries,list):
                        db.executemany("""UPDATE jobs SET prompt='',answer=NULL
                            WHERE device=? AND thread=? AND turn=? AND origin='web' AND kind='send'
                              AND state='done' AND prompt=? AND answer=? AND issue IS NOT NULL""",
                            [(key,j["thread"],e["turn"],e["question"],e["answer"]) for e in entries
                             if isinstance(e,dict) and all(isinstance(e.get(k),str) and e[k] for k in ("turn","question","answer"))])
                db.execute("DELETE FROM jobs WHERE device=? AND kind='history' AND id<>? AND state IN ('done','failed')",(key,j["id"]))
            if j["origin"]=="hermes":
                import delivery
                delivery.finish(db,'codex-'+j['id'],text)
                db.commit()
        return {"ack":j["id"]}
    j=db.execute("SELECT * FROM jobs WHERE device=? AND state IN ('queued','working','stopping') ORDER BY created LIMIT 1",(key,)).fetchone()
    if not j:
        # Start a queued message only after the previous turn and its receipt have closed.
        q=db.execute("""select f.id,f.prompt,j.root,j.thread from followups f join jobs j on f.job=j.id
            where j.device=? and j.state='done' and f.kind='queue' and f.state='pending' order by f.created limit 1""",(key,)).fetchone()
        if q and not db.execute("select 1 from jobs where device=? and state in ('assigning','syncing')",(key,)).fetchone():
            db.commit()
            try:handle(db,"send",dict(q),followup=q["id"])
            except Problem as exc:
                if str(exc)!="api.busy":
                    db.execute("update followups set state='missed' where id=? and state='pending'",(q["id"],))
        return {"online":True}
    if j["state"] in ("working","stopping") and not f.get("accepted"):
        # A new client process cannot safely replay an already accepted turn.
        if j["kind"] in ("read","history"):
            db.execute("UPDATE jobs SET state='queued' WHERE id=?",(j["id"],))
        else:
            db.execute("UPDATE jobs SET state='syncing',answer='本机程序已重启，未重复派单。请核对原会话。' WHERE id=?",(j["id"],))
            db.execute("UPDATE followups SET state='missed' WHERE job=? AND state='pending'",(j["id"],))
            db.execute("INSERT INTO job_receipts(job,terminal) VALUES(?,'failed')",(j["id"],))
            return settle(db,j["id"])
        return {"online":True}
    if j["state"]=="queued":
        require(not f.get("accepted") or f["accepted"]==j["id"],"api.inactive_task")
        if j["kind"]=="send" and j["run"] and j["issue"] and (not mode or accepted):
            # This is the last point before native execution, including legacy
            # clients which start on delivery. Re-read local state after I/O.
            db.commit()
            c=vault("paperclip-codex")
            issue=pc(c,"issues/"+j["issue"])
            db.execute("BEGIN IMMEDIATE")
            current=device(db)
            require(current and current["fingerprint"]==key and d["code"]==current["code"],"api.device_changed")
            now=db.execute("SELECT * FROM jobs WHERE id=?",(j["id"],)).fetchone()
            if now["state"]!="queued":
                if now["state"]=="syncing":return settle(db,j["id"])
                if now["state"]=="working" and accepted:return {"busy":accepted}
                if now["state"]=="stopping" and accepted:return {"stop":accepted}
                return {"ack":j["id"]} if accepted else {"online":True}
            if (not same_issue(c,now,issue) or issue.get("status")!="in_progress"
                    or issue.get("checkoutRunId")!=now["run"]
                    or issue.get("description",now["prompt"])!=now["prompt"]):
                cancelled=same_issue(c,now,issue) and issue.get("status")=="cancelled"
                db.execute("UPDATE jobs SET state=?,unconfirmed=? WHERE id=?",
                           ("stopped" if cancelled else "failed","" if cancelled else "checkout",j["id"]))
                return {"ack":j["id"]} if accepted else {"online":True}
            if now["origin"]=="team" and now["model"] and not report_ready(db,now,current):
                db.execute("UPDATE jobs SET state='syncing',answer='Selected model unavailable.' WHERE id=?",(j["id"],))
                db.execute("INSERT INTO job_receipts(job,terminal) VALUES(?,'failed')",(j["id"],))
                return settle(db,j["id"])
        if f.get("accepted")==j["id"]:
            db.execute("UPDATE jobs SET state='working' WHERE id=?",(j["id"],))
            return {"busy":j["id"]}
        project=next((g["id"] for g in (json.loads(d["folders"]) or []) if g["path"]==j["root"]),None)
        payload={k:j[k] for k in ("id","root","thread","prompt","kind","model","effort","speed")}|{"project":project}
        if j["kind"]=="send" and not mode:
            # Legacy clients start on delivery. New clients wait for busy before running.
            db.execute("UPDATE jobs SET state='working' WHERE id=?",(j["id"],))
        if team and j["kind"]=="send":
            payload.update(gateway=team_key("job-"+j["id"]),delegated=j["origin"]=="team")
        return {"job":payload}
    require(f.get("accepted")==j["id"],"api.inactive_task")
    if j["state"]=="working" and j["can_steer"]:
        message=db.execute("select id,prompt from followups where job=? and kind='steer' and state='pending' order by created limit 1",(j["id"],)).fetchone()
        if message:return {"busy":j["id"],"steer":dict(message)}
    return {"stop":j["id"]} if j["state"]=="stopping" else {"busy":j["id"]}


def acknowledge(db,job,ack):
    if ack and ack.get("id"):
        db.execute("update followups set state=? where id=? and job=? and state='pending' and kind='steer'",("accepted" if ack.get("ok") else "missed",ack["id"],job))

