"""Desktop binding and links to native Paperclip issues. Shared by UI and Hermes."""
import ntpath, hashlib, json, secrets, time, uuid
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
    for table,column,default in [("desktop","mode",""),("desktop","team",""),("desktop","feed",""),("desktop","feed_status",""),("desktop","models","[]"),("jobs","model",""),("desktop","folders","null"),("jobs","can_steer",""),("desktop","choices","[]"),("jobs","effort",""),("jobs","speed","")]:
        if not any(row[1]==column for row in db.execute("PRAGMA table_info("+table+")")):
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")

def remote_enabled():
    return not public_site.ENABLED or public_site.secure()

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
    mode=json.loads(d["mode"]) if "mode" in d.keys() and d["mode"] else None
    return dict(readOnly=mode,team=machine and "team" in d.keys() and d["team"]=="yes",machine=d["machine"],projects=[g["path"] for g in groups],groups=groups,
                allProjects=machine,online=bool(recent(d)),code=d["code"],threads=threads,models=json.loads(d["models"]),choices=json.loads(d["choices"]) if "choices" in d.keys() else [])

def listing(db):
    d=device(db)
    if not d:return []
    job=db.execute("SELECT prompt FROM jobs WHERE device=? AND state NOT IN ('done','failed','stopped') ORDER BY created LIMIT 1",(d["fingerprint"],)).fetchone()
    return [dict(name="Codex",platform="本地",task=job[0][:120] if job else d["machine"],
                 status="offline" if not recent(d) else "busy" if job else "idle")]

def snapshot(db,private=True):
    d=device(db)
    pending=device(db,2)
    out={"device":public(d) if d else None,"tasks":[]}
    if d and not private:out["device"].pop("code")
    if private and recent(pending):
        out["request"]={k:v for k,v in public(pending).items() if k!="threads"}
    if d:
        rows=db.execute("""SELECT id,root,thread,kind,prompt,state,created,number,answer,turn,model,effort,speed,can_steer FROM jobs
        WHERE device=? AND coalesce(origin,'web')!='team' ORDER BY created DESC LIMIT 80""",(d["fingerprint"],))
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

def assign(c,agent,prompt,suffix="",*,parent=None):
    fields={"title":prompt.splitlines()[0][:96]+suffix,"description":prompt,"status":"todo","assigneeAgentId":agent}
    if parent:fields["parentId"]=parent
    return pc(c,"companies/"+c["company"]+"/issues",fields)

def handle(db,action,f,origin="web",*,followup=None):
    if not remote_enabled():
        if action=="status":return {"device":None,"tasks":[]}
        raise Problem("api.member_https")
    if action=="status":return snapshot(db,origin=="web")
    if action=="approve" and origin=="web":
        db.execute("BEGIN IMMEDIATE")
        p=device(db,2)
        require(recent(p) and p["code"]==f.get("code"),"api.pairing_expired")
        require(not device(db),"api.disconnect")
        db.execute("UPDATE desktop SET slot=1 WHERE slot=2")
        return snapshot(db)
    if action=="forget" and origin=="web":
        db.execute("BEGIN IMMEDIATE")
        d=device(db)
        require(d and d["code"] and f.get("code")==d["code"],"api.device_changed")
        key=d["fingerprint"]
        require(not db.execute("SELECT 1 FROM jobs WHERE device=? AND state NOT IN ('done','failed','stopped')",(key,)).fetchone(),"api.wait_task")
        require(not db.execute("""SELECT 1 FROM followups f JOIN jobs j ON f.job=j.id
                WHERE j.device=? AND f.state='pending'""",(key,)).fetchone(),"api.wait_task")
        db.execute("DELETE FROM desktop WHERE slot=1 AND fingerprint=? AND code=?",(key,f["code"]))
        return {}
    d=device(db)
    require(d,"api.local")
    key=d["fingerprint"]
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
    if not root and not tid and action=="send" and len(roots)==1 and roots!=["*"]:root=roots[0]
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
    if followup:
        require(db.execute("""UPDATE followups SET state='dispatched' WHERE id=? AND state='pending'
            AND job IN (SELECT id FROM jobs WHERE device=? AND state='done')""",(followup,key)).rowcount,"api.pending")
    db.execute("INSERT INTO jobs(id,device,root,thread,kind,prompt,state,created,origin,model,effort,speed) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (jid,key,root,tid,action,prompt,"assigning" if action=="send" else "queued",time.time(),origin,model,effort,speed))
    db.commit()
    if origin=='hermes':
        import delivery
        delivery.reserve(db,'codex-'+jid,delivery.address(db))
        db.commit()
    if action in ("read","history"):return {"id":jid}
    try:
        c=vault("paperclip-codex")
        issue=assign(vault("paperclip-hermes") if origin=="hermes" else c,c["agent"],prompt," · "+jid[:8])
        db.execute("UPDATE jobs SET issue=?,number=? WHERE id=?",(issue["id"],issue["identifier"],jid))
        return {"id":jid,"number":issue["identifier"]}
    except Exception:
        db.execute("UPDATE jobs SET state='failed',answer='未确认工单创建，未发送给电脑。' WHERE id=?",(jid,))
        db.commit()
        raise Problem("api.paperclip_task") from None

def report_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS report_tasks(
        issue TEXT PRIMARY KEY, occurrence TEXT NOT NULL, agent TEXT NOT NULL,
        model TEXT NOT NULL, contributor INTEGER NOT NULL, UNIQUE(occurrence))""")


def team_models(d):
    if not recent(d) or d["team"]!="yes" or json.loads(d["roots"])!=["*"]:return []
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
    # Direct dispatch commits its issue ID just after Paperclip has scheduled this wake.
    for _ in range(20):
        job=db.execute("SELECT id,state FROM jobs WHERE issue=?",(uid,)).fetchone()
        if job or not db.execute("SELECT 1 FROM jobs WHERE state='assigning' AND issue IS NULL").fetchone():break
        time.sleep(.25)
    db.execute("BEGIN IMMEDIATE")
    job=db.execute("SELECT id,state FROM jobs WHERE issue=?",(uid,)).fetchone()
    if job:
        if job["state"]!="assigning":return
        db.execute("UPDATE jobs SET run=?,state='queued' WHERE id=?",(run,job["id"]))
    else:
        import team
        sender=issue.get("createdByAgentId")
        if not sender or sender==c["agent"] or not any(m["id"]==sender for m in team.members(db)):return
        d=device(db)
        prompt=(issue.get("description") or issue["title"]).strip()
        # The assignment and local model binding commit in one transaction.
        # A late wake for a retired occurrence cannot become a default turn.
        binding=db.execute("SELECT * FROM report_tasks WHERE issue=?",(uid,)).fetchone()
        model=""
        if binding:
            active=db.execute("""SELECT 1 FROM occurrences WHERE id=? AND issue=?
                AND state IN ('working','assigned','blocked','in_review')""",(binding["occurrence"],uid)).fetchone()
            if (active and binding["agent"]==c["agent"] and sender==vault("paperclip-hermes")["agent"]
                    and binding["model"] in team_models(d)):
                model=binding["model"]
        if ((binding or marker) and not model or
            not recent(d) or d["team"]!="yes" or json.loads(d["roots"])!=["*"] or not 0<len(prompt)<=16000 or
            db.execute("SELECT 1 FROM jobs WHERE state NOT IN ('done','failed','stopped')").fetchone()):
            db.rollback()
            pc(c,path,{"status":"blocked","comment":"Codex unavailable for a new independent session."},run)
            return
        job={"id":uuid.uuid4().hex}
        db.execute("""INSERT INTO jobs(id,device,root,thread,kind,prompt,state,created,origin,issue,number,run,model)
            VALUES(?, ?,':recent','','send',?,'queued',?,'team',?,?,?,?)""",
            (job["id"],d["fingerprint"],prompt,time.time(),uid,issue["identifier"],run,model))
    db.commit()
    while True:
        state=db.execute("SELECT state FROM jobs WHERE id=?",(job["id"],)).fetchone()[0]
        if state in ("done","failed","stopped"):return
        if state=="syncing" and db.execute("SELECT 1 FROM job_receipts WHERE job=? AND retry<=?",
                                          (job["id"],time.time())).fetchone():
            settle(db,job["id"])
        time.sleep(.6)

def sync_issue(j,terminal):
    # Never create another issue. A lost PATCH response may already have committed.
    c=vault("paperclip-codex")
    path="issues/"+j["issue"]
    status="done" if terminal=="done" else "cancelled"
    def same(issue):
        return (issue.get("id")==j["issue"] and issue.get("companyId")==c["company"]
                and issue.get("assigneeAgentId")==c["agent"] and issue.get("identifier")==j["number"])
    def matches(comment):
        return (comment and not comment.get("deletedAt") and comment.get("issueId")==j["issue"]
                and comment.get("companyId")==c["company"] and comment.get("authorAgentId")==c["agent"]
                and comment.get("createdByRunId")==j["run"] and comment.get("body")==j["answer"])
    issue=pc(c,path)
    if not same(issue):return False
    if (not j["verify_only"] and issue.get("status")=="in_progress"
            and j["run"] and issue.get("checkoutRunId")==j["run"]):
        issue=pc(c,path,{"status":status,"comment":j["answer"]},j["run"])
        if not same(issue):return False
        if issue.get("status")==status and matches(issue.get("comment")):return True
    if issue.get("status")!=status:return False
    return any(matches(m) for m in pc(c,path+"/comments?order=desc&limit=20"))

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
            feed=db.execute("SELECT feed FROM desktop WHERE slot=1 AND fingerprint=?",(j["device"],)).fetchone()
            if feed and not (feed[0] and feed[0]==archive.active_generation()) and not db.execute(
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

def poll(db,f,secret):
    require(remote_enabled(),"api.member_https")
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
        mode,team=permissions(f,roots)
        machine=f["machine"][:100]
        same=p and p["fingerprint"]==key and json.loads(p["roots"])==roots and p["machine"]==machine
        code=p["code"] if same and p["mode"]==mode and p["team"]==team else secrets.token_hex(4)
        db.execute("REPLACE INTO desktop(slot,fingerprint,machine,roots,seen,catalog,code,mode,team) VALUES(2,?,?,?,?,?,?,?,?)",
                   (key,machine,json.dumps(roots),time.time(),"[]",code,mode,team))
        return {"waiting":True,"code":code}
    require(json.loads(d["roots"])==roots,"api.scope")
    mode,team=permissions(f,roots)
    require(mode==d["mode"] and team==(d["team"] if roots==["*"] else ""),"api.scope")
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
    db.execute("UPDATE desktop SET seen=?,team=? WHERE slot=1",(time.time(),team))
    # A withdrawn offer can lose its ACK before the worker has any result to resend.
    accepted=f.get("accepted")
    if accepted and f.get("result") is None and db.execute("""SELECT 1 FROM jobs
            WHERE device=? AND id=? AND state IN ('done','failed','stopped')""",(key,accepted)).fetchone():
        return {"ack":accepted}
    live=f.get("live") or {}
    if live.get("job") and live.get("job")==f.get("accepted") and live.get("turn") and live.get("thread"):
        root=live.get("root","")
        if local_path(root) and (roots==["*"] or root in roots):
            db.execute("""update jobs set root=?,thread=?,turn=?,can_steer='yes' where device=? and id=? and state='working'
                    and (thread='' or thread=?) and (root=? or root=':recent')""",
                    (root,live["thread"],live["turn"],key,live["job"],live["thread"],root))
            acknowledge(db,live["job"],live.get("ack"))
    answer=f.get("result")
    if not answer:
        syncing=db.execute("SELECT id FROM jobs WHERE device=? AND state='syncing' LIMIT 1",(key,)).fetchone()
        if syncing:return settle(db,syncing[0])
        pending=db.execute("""SELECT id,model,issue FROM jobs WHERE device=? AND state='queued'
            AND origin='team' AND model!=''""",(key,)).fetchone()
        if pending and (mode or pending["id"]!=f.get("accepted")):
            bound=db.execute("""SELECT 1 FROM report_tasks t JOIN occurrences o
                ON o.id=t.occurrence AND o.issue=t.issue WHERE t.issue=? AND t.model=?
                AND o.state IN ('working','assigned','blocked','in_review')""",
                (pending["issue"],pending["model"])).fetchone()
            # Rust sends null between catalog refreshes. A list (including [])
            # already replaced this paired device's cache above.
            if not bound or pending["model"] not in team_models(device(db)):
                answer=dict(id=pending["id"],state="failed",text="Selected model unavailable.")
    if answer:
        j=db.execute("SELECT * FROM jobs WHERE id=? AND device=?",(answer["id"],key)).fetchone()
        require(j,"api.task_missing")
        if j["state"]=="syncing":
            # Pre-upgrade syncing rows have no saved terminal. Only the original
            # device receipt may supply it, and never replace the stored text.
            if not db.execute("SELECT 1 FROM job_receipts WHERE job=?",(j["id"],)).fetchone():
                require(j["kind"]=="send" and j["run"] and j["issue"] and j["answer"]==answer["text"]
                        and answer["state"] in ("done","failed","stopped"),"api.result")
                db.execute("INSERT INTO job_receipts(job,terminal) VALUES(?,?)",(j["id"],answer["state"]))
            return settle(db,j["id"])
        require(j["state"]!="assigning","api.inactive_task")
        if j["state"]=="queued" and j["kind"]=="send" and mode and f.get("result"):
            raise Problem("api.inactive_task")
        if j["state"] in ("working","stopping","queued"):
            require(not answer.get("thread") or not j["thread"] or answer["thread"]==j["thread"],"api.chat_select")
            require(not answer.get("turn") or not j["turn"] or answer["turn"]==j["turn"],"api.inactive_turn")
            acknowledge(db,j["id"],answer.get("ack"))
            if j["root"]==":recent" and local_path(answer.get("root","")):
                db.execute("update jobs set root=? where id=?",(answer["root"],j["id"]))
            state=answer["state"]
            require(state in ("done","failed","stopped"),"api.result")
            text=answer["text"]
            if state=="done" and j["origin"]=="team" and j["model"] and answer.get("actualModel")!=j["model"]:
                state,text="failed","Selected model not confirmed."
            db.execute("update followups set state='missed' where job=? and state='pending' and (kind='steer' or ?!='done')",(j["id"],state))
            if answer.get("usage") and j["kind"]=="send":
                import meter
                meter.record(db,"codex",answer.get("actualModel") or j["model"],answer["usage"],j["id"])
            db.execute("UPDATE jobs SET thread=?,turn=?,answer=?,state='syncing' WHERE id=?",
                       (answer.get("thread") or j["thread"],answer.get("turn") or j["turn"],text,j["id"]))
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
        q=db.execute("""select f.id,f.prompt,j.root,j.thread,j.model,j.effort,j.speed from followups f join jobs j on f.job=j.id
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

