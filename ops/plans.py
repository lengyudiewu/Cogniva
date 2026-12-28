"""Hermes owns dates and triggers. Local rows link a native occurrence to its authorized action."""
import calendar
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import threading
import time
import uuid
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

import archive, desktop, knowledge, locker, portal, studio, team, viking
from studio import ensure

CONTROL=threading.Lock()
MUTATE=threading.Lock()
# Native OVPack exports may take minutes. Keep one exporter and let
# Paperclip accept and return assignments independently of that work.
WORK={kind:threading.Event() for kind in ("agent","backup")}
SCOPES=("knowledge","history","memory","compiled","settings")

def schema(db):
    desktop.report_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS plan_routes(
        ref TEXT PRIMARY KEY, job TEXT UNIQUE, route TEXT NOT NULL, retired INTEGER DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS occurrences(
        id TEXT PRIMARY KEY, job TEXT, execution TEXT UNIQUE, instant TEXT NOT NULL,
        name TEXT NOT NULL, state TEXT NOT NULL, kind TEXT NOT NULL, route TEXT, payload TEXT,
        issue TEXT, document TEXT, notices TEXT, detail TEXT, created INTEGER NOT NULL,
        bytes INTEGER, checksum TEXT)""")
    # A failed run loses its route. Keep the issue date even after a plan edit or removal.
    # NULL predates this evidence, empty string denotes a non-edition.
    if not any(r[1]=="edition_day" for r in db.execute("PRAGMA table_info(occurrences)")):
        db.execute("ALTER TABLE occurrences ADD COLUMN edition_day TEXT")
    db.execute("CREATE INDEX IF NOT EXISTS occur_job ON occurrences(job,created DESC)")
    db.execute("CREATE INDEX IF NOT EXISTS occur_state ON occurrences(state,created)")
    db.execute("CREATE INDEX IF NOT EXISTS occur_issue ON occurrences(issue) WHERE document IS NOT NULL")

def publication_record(db,*,issue=None,document=None):
    # The local completion receipt, never an editable title, tag or markdown
    # link, establishes which private publication belongs to this issue.
    if issue:
        row=db.execute("""SELECT id,document,issue FROM occurrences WHERE issue=? AND state='done'
                        AND document IS NOT NULL LIMIT 1""",(issue,)).fetchone()
    elif document:
        uid=document.rsplit("/",1)[-1].removeprefix("edition-").removesuffix(".md")
        row=db.execute("""SELECT id,document,issue FROM occurrences WHERE id=? AND state='done'
                        AND document=?""",(uid,document)).fetchone()
    else:return None
    if row and row["document"]==viking.LIBRARY+"/edition-"+row["id"]+".md":
        return row

def publication(db,*,issue=None,document=None):
    row=publication_record(db,issue=issue,document=document)
    if row:return row["document"] if issue else row["issue"]

def control(op,**fields):
    # Exactly one editor. The runner has access only to the native cron API.
    with CONTROL:
        nonce=secrets.token_hex(14)
        locker.write("clock-in.json",dict(args=dict(op=op,**fields),nonce=nonce,until=time.time()+17))
        end=time.monotonic()+18
        while time.monotonic()<end:
            time.sleep(.11)
            reply=locker.read("clock-out.json",{}) or {}
            if reply.get("nonce")!=nonce:continue
            locker.write("clock-out.json",None)
            if reply.get("error"):raise studio.Issue(reply["error"])
            return reply["data"]
        raise studio.Issue("api.plan_slow")

def zone(db):
    return db.execute("SELECT zone FROM owner WHERE id=1").fetchone()[0] or "UTC"

def timing(data,tz):
    cadence=data["repeat"]
    value=data["time"]
    ensure(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",value),"api.plan_time")
    h,m=map(int,value.split(":"))
    if cadence=="once":
        at=dt.datetime.fromisoformat(data["date"]+"T"+value)
        local=at.replace(tzinfo=ZoneInfo(tz))
        ensure(at.tzinfo is None and local.timestamp()>time.time()+2 and
               dt.datetime.fromtimestamp(local.timestamp(),local.tzinfo)==local,"api.plan_time")
        return local.isoformat()
    dom=dow="*"
    if cadence=="weekly":
        values=sorted(set(int(v) for v in data.get("week","").split(",") if v))
        ensure(values and min(values)>=1 and max(values)<=7,"api.plan_days")
        dow=",".join(str(v%7) for v in values)
    elif cadence=="monthly":
        day=int(data["month"])
        ensure(1<=day<=31,"api.plan_time")
        dom=str(day)
    else:ensure(cadence=="daily","api.plan_time")
    return f"{m} {h} {dom} * {dow}"

def options(db):
    # Include only enrolled members and never a device whose owner has not
    # enabled independent work.
    ids,c=portal.identities(db)
    if not c:return []
    eligible={m["id"]:m["adapter"] for m in team.members(db,adapters=True)}
    result=[]
    for m in portal.roster(db,ids,{},[],False):
        uid=m["id"]
        if uid not in eligible or m["status"] in ("offline","unknown"):continue
        entry=dict(id=uid,name=m["name"],role=m["role"])
        if uid==c["agent"] and m["role"]=="codex" and eligible[uid]=="http":
            models=desktop.team_models(desktop.device(db))
            if models:entry["models"]=models
        result.append(entry)
    return result

def check_models(route,people):
    models=route.get("models",{})
    # One enrolled desktop today. Never accept arbitrary Paperclip config.
    ensure(isinstance(models,dict) and len(models)<=1,"api.models_changed")
    for uid,value in models.items():
        ensure(route.get("edition") and uid in [route["agent"],*route["partners"]]
               and isinstance(value,str) and value and value in people.get(uid,{}).get("models",[]),
               "api.models_changed")
    return models

def scopes(d):
    values=d.get("scopes","").split(",")
    ensure(values and set(values)<=set(SCOPES),"api.plan_scope")
    return sorted(set(values))

def spec(db,d):
    name=d["name"].strip()
    ensure(0<len(name)<=80 and not re.search(r"[\r\n\x00]",name),"api.plan_input")
    kind=d["kind"]
    text=""
    if kind=="backup":
        route=dict(kind=kind,scopes=scopes(d))
    else:
        ensure(kind=="agent","api.plan_input")
        text=d["prompt"].strip()
        ensure(0<len(text)<=13500 and "\0" not in text,"api.plan_input")
        eligible={p["id"]:p for p in options(db)}
        target=d["agent"]
        partners=sorted({p for p in d.get("partners","").split(",") if p})
        ensure(target in eligible and target not in partners and set(partners)<=eligible.keys(),"api.plan_member")
        route=dict(kind=kind,agent=target,partners=partners,edition=d.get("edition")=="1",
                   lang="en" if d.get("lang")=="en" else "zh")
        ensure(not route["edition"] or d["repeat"]=="daily","api.plan_daily")
    ensure(not {"model","reportModel","adapterConfig","assigneeAdapterOverrides"}.intersection(d),"api.models_changed")
    if "models" in d:
        ensure(route.get("edition") and isinstance(d["models"],str),"api.models_changed")
        try:
            pairs=json.loads(d["models"],object_pairs_hook=lambda entries:entries)
            ensure(d["models"].lstrip().startswith("{") and len(pairs)==1,"api.models_changed")
            route["models"]=dict(pairs)
        except (ValueError,TypeError):
            raise studio.Issue("api.models_changed")
        check_models(route,eligible)
    ensure(not archive.SENSITIVE.search(name+"\n"+text),"api.plan_secret")
    return route,dict(name=name,prompt=text,expression=timing(d,zone(db)))

def data_for(db,row):
    if row.get("target",{}).get("kind")=="compile":return row
    record=db.execute("SELECT route FROM plan_routes WHERE job=? AND ref=? AND retired=0",
                      (row["id"],row["ref"])).fetchone() if row["ref"] else None
    row["target"]=json.loads(record[0]) if record else dict(kind="native")
    latest=db.execute("SELECT id,state,issue,created,document FROM occurrences WHERE job=? ORDER BY created DESC,rowid DESC LIMIT 1",
                      (row["id"],)).fetchone()
    if latest:row["latest"]=dict(latest)
    return row

def change(db,d):
    op=d["op"]
    if op=="create":
        token=uuid.UUID(d["request"]).hex
        old=db.execute("SELECT job,retired FROM plan_routes WHERE ref=?",(token,)).fetchone()
        if old:
            ensure(not old["retired"],"api.plan_missing")
            if old["job"]:return dict(id=old["job"])
        route,params=spec(db,d)
        row=control("create",ref=token,**params)
        db.execute("INSERT INTO plan_routes(ref,job,route) VALUES(?,?,?)",(token,row["id"],json.dumps(route)))
        return dict(id=row["id"])
    ident=d["id"]
    if op=="edit":
        row=data_for(db,control("get",id=ident))
        if row["target"]["kind"]=="native":
            return control("edit",id=ident,expression=timing(d,row["zone"] or zone(db)))
        route,params=spec(db,d)
        ensure(route["kind"]==row["target"]["kind"],"api.plan_input")
        updated=control("edit",id=ident,ref=row["ref"],**params)
        db.execute("UPDATE plan_routes SET route=? WHERE job=? AND retired=0",(json.dumps(route),ident))
        return updated
    ensure(op in ("pause","resume","trigger","remove"),"api.plan_input")
    if op=="trigger":
        ensure(not db.execute("SELECT 1 FROM occurrences WHERE job=? AND state IN ('queued','working','assigned')",(ident,)).fetchone(),"api.plan_busy")
    result=control(op,id=ident)
    if op=="remove":db.execute("UPDATE plan_routes SET retired=1 WHERE job=?",(ident,))
    return result

def ready(db):
    cfg=studio.config(db)
    return bool(cfg.get("active") and cfg.get("model") and studio.report(cfg).get("online"))

def key(*args):
    return hashlib.sha256(json.dumps(args).encode()).hexdigest()[:32]

def enqueue(db,uid,name,route,job=None,execution=None,instant=None,prompt=None):
    import delivery
    now=int(time.time())
    if route["kind"]=="agent":
        route=dict(route,destination=delivery.address(db),zone=zone(db),author=portal.identities(db)[0].get(route["agent"],"agent"))
        route["learningEpoch"]=studio.config(db).get("autoLearning")
    instant=instant or portal.utc(now)
    edition_day=(dt.datetime.fromtimestamp(portal.decode(instant),ZoneInfo(route["zone"])).date().isoformat()
                 if route.get("edition") else "")
    inserted=db.execute("""INSERT OR IGNORE INTO occurrences
        (id,job,execution,instant,name,state,kind,route,payload,created,edition_day) VALUES(?,?,?,?,?,'queued',?,?,?,?,?)""",
        (uid,job,execution,instant,name,route["kind"],json.dumps(route),prompt,now,edition_day)).rowcount
    db.commit()
    if inserted:WORK[route['kind']].set()
    return bool(inserted)

def fire(db,ref):
    schema(db)
    ensure(re.fullmatch("[a-f0-9]{32}",ref),"api.plan_proof")
    with MUTATE:
        row=db.execute("SELECT job,route FROM plan_routes WHERE ref=? AND retired=0",(ref,)).fetchone()
        ensure(row,"api.plan_missing")
        receipt=control("check",id=row["job"],ref=ref)
        stamp=dt.datetime.fromisoformat(receipt["instant"])
        ensure(stamp.tzinfo is not None,"api.plan_proof")
        ident=key(row["job"],stamp.astimezone(dt.timezone.utc).isoformat())
        inserted=enqueue(db,ident,receipt["name"],json.loads(row["route"]),row["job"],receipt["execution"],
                         receipt["instant"],receipt["prompt"])
    return dict(accepted=True,duplicate=not inserted)

def edition(day,lang):
    names=["日报","周报","月报"] if lang!="en" else ["Daily","Weekly","Monthly"]
    return ("、" if lang!="en" else " + ").join(
        label for label,eligible in zip(names,(True,day.weekday()==6,
        day.day==calendar.monthrange(day.year,day.month)[1])) if eligible)

def instruction(name,text,route,available,day):
    lang=route["lang"]
    parts=[text]
    if route.get("partners"):
        names=", ".join(available[p]+" ("+p+")" for p in route["partners"])
        parts.append(("请通过 Paperclip 邀请以下成员协作，交付时保留不同意见。 " if lang=="zh" else
                     "Invite these members through Paperclip. Keep any differences of opinion. ")+names)
    if route.get("edition"):
        title=name+" · "+edition(day,lang)+" · "+day.isoformat()
        if lang=="zh":
            parts.append("请完成一份《"+title+"》。重叠周期合为一份。最终回复先写可直接通知的精华，另起一行写 ---，再写含依据的全文。")
        else:
            parts.append("Write one combined edition of "+title+". Put the brief first, then a line containing only --- and the full report with its sources.")
    return "\n\n".join(parts)

def dispatch(db,record):
    route=json.loads(record["route"])
    if record["kind"]=="backup":
        import parcels
        parcels.build(db,record["id"],route["scopes"])
        return
    people={p["id"]:p for p in options(db)}
    available={uid:p["name"] for uid,p in people.items()}
    target=route["agent"]
    ensure(all(i in available for i in [target,*route["partners"]]),"api.plan_member")
    models=check_models(route,people)
    contributor=next((uid for uid in route["partners"] if uid in models),None)
    day=dt.datetime.fromtimestamp(portal.decode(record["instant"]),ZoneInfo(route["zone"])).date()
    if contributor:
        # The author cannot be relied on to delegate with overrides. Collect a
        # separate, explicitly bound contribution before issuing the final task.
        target=route["contributor"]=contributor
        prompt=record["payload"]+"\n\n"+day.isoformat()+(" 请只提交研究依据和不同意见，由主笔合稿。" if route["lang"]=="zh"
            else " Submit evidence and dissent only. The author will compile the report.")
    else:
        prompt=instruction(record["name"],record["payload"],route,available,day)
    actor=locker.vault("paperclip-hermes")
    ensure(0<len(prompt)<=16000 and not archive.SENSITIVE.search(prompt),"api.plan_input")
    # A scheduled agent can create an assigned issue but cannot PATCH it
    # without a heartbeat. Use one POST, never replay a lost response.
    fields=dict(title=record["name"][:90],description=prompt,status="todo",assigneeAgentId=target)
    if models:
        ensure(not db.execute("SELECT 1 FROM report_tasks WHERE occurrence=?",(record["id"],)).fetchone(),
               "api.plan_restart")
        # Paperclip otherwise merges open, same-title issues across 48 hours.
        fields.update(allowDuplicate=True,idempotencyKey="report-"+key(record["id"],target),
                      assigneeAdapterOverrides=dict(adapterConfig=dict(payloadTemplate=dict(cognivaReport=record["id"]))))
    if route.get("contributionIssue"):
        fields.update(allowDuplicate=True,idempotencyKey="report-"+key(record["id"],target))
    issue=desktop.pc(actor,"companies/"+actor["company"]+"/issues",fields)
    if models or route.get("contributionIssue"):
        ensure(not issue.get("deduplicated") and issue.get("assigneeAgentId")==target
               and issue.get("companyId")==actor["company"],"api.plan_rejected")
    if models:
        uid=str(uuid.UUID(issue["id"]))
        db.execute("INSERT INTO report_tasks VALUES(?,?,?,?,?)",
                   (uid,record["id"],target,models[target],int(bool(contributor))))
    db.execute("UPDATE occurrences SET state='assigned',payload=?,route=?,issue=? WHERE id=?",
               (record["payload"] if contributor else None,json.dumps(route),issue["id"],record["id"]))
    db.commit()

def paper(record,route,answer,day):
    # The author (not another model) supplies both versions.
    match=re.search(r"\r?\n---[ \t]*\r?\n",answer)
    if not match or not answer[:match.start()].strip() or not answer[match.end():].strip():
        raise studio.Issue("api.edition_parts")
    digest,body=answer[:match.start()],answer[match.end():]
    ensure(not archive.SENSITIVE.search(answer),"api.plan_secret")
    title=record["name"]+" · "+edition(day,route["lang"])+" · "+day.isoformat()
    uri=viking.LIBRARY+"/edition-"+record["id"]+".md"
    # The digest is forwarded, not stored in the body. Bind both parts to this assignment.
    source=json.dumps([record["id"],record["issue"],route["agent"],answer],ensure_ascii=False)
    tags=[knowledge.ORIGIN,"kind=report","by="+route["author"],"title="+title,"issue="+record["issue"],
          "delivery="+hashlib.sha256(source.encode()).hexdigest()]
    client=viking.Client()
    with knowledge.document_lock(uri):
        try:
            knowledge.create_document(client,uri,body,tags,report_busy=True)
        except HTTPError as exc:
            # Preserve missing/denied handling and transient transport recovery.
            if 400<=exc.code<500 and exc.code not in (403,404,408,425,429):
                raise studio.Issue("api.plan_rejected") from None
            raise
        except studio.Issue as exc:
            if str(exc)!="api.knowledge_exists":raise
            # A prior create may have committed before the local receipt. Never adopt
            # a namesake, a legacy report without evidence, or an edited/shared copy.
            try:
                meta=client("fs/attrs",uri=uri)
                attrs=meta.get("attrs") if isinstance(meta,dict) else None
                saved=attrs.get("tags") if isinstance(attrs,dict) else None
                if not (isinstance(saved,list) and len(saved)==len(tags) and all(t in saved for t in tags)):raise
                access=client("acl",uri=uri)
                if not (isinstance(access,dict) and access.get("acl_mode")=="restricted" and
                        access.get("effective_entries")==viking.PRIVATE["entries"]):raise
                if client("content/read",uri=uri,raw="true")!=body:raise
            except (OSError,ValueError,RuntimeError):
                # The destination exists. Failure to verify it is not a pending create.
                raise studio.Issue("api.operation_failed") from None
    return digest,uri

def collect(db,r,c=None):
    import delivery
    if c is None:c=locker.vault("paperclip-hermes")
    issue=portal.details(c,{"id":r["issue"]})
    if issue["status"] not in ("done","blocked","cancelled","in_review"):return
    route=json.loads(r["route"])
    contributor=route.get("contributor")
    assignee=contributor or route["agent"]
    if issue["agent"]!=assignee:
        raise studio.Issue("api.plan_member")
    body=next((m["body"] for m in issue["messages"] if m["agent"]==assignee),"")
    full_answer=body
    result=issue["status"]
    uri=None
    if result=="done":
        if not body:
            # A status can arrive before the agent's final comment.
            if time.time()-portal.decode(issue["at"])<120:return
            raise studio.Issue("api.plan_reply")
        if route.get("models"):
            job=db.execute("SELECT state FROM jobs WHERE issue=? AND origin='team' AND model=?",
                           (r["issue"],route["models"][assignee])).fetchone()
            if job and job[0]=="syncing" and time.time()-portal.decode(issue["at"])<120:return
            ensure(job and job[0]=="done","api.models_changed")
        if contributor:
            ensure(not archive.SENSITIVE.search(body),"api.plan_secret")
            heading="Codex 已交稿，请直接参考并保留不同意见，无需再邀请。 " if route["lang"]=="zh" else "Codex already contributed. Preserve dissent and do not invite again. "
            payload=r["payload"]+"\n\n"+heading+"\n"+body
            ensure(len(payload)<=16000,"api.plan_input")
            route["partners"].remove(contributor)
            route["contributionIssue"]=r["issue"]
            del route["contributor"],route["models"]
            db.execute("""UPDATE occurrences SET state='queued',issue=NULL,route=?,payload=?
                          WHERE id=? AND issue=?""",(json.dumps(route),payload,r["id"],r["issue"]))
            db.commit()
            WORK["agent"].set()
            return
        if route.get("edition"):
            day=dt.datetime.fromtimestamp(portal.decode(r["instant"]),ZoneInfo(route["zone"])).date()
            try:
                body,uri=paper(r,route,body,day)
            except knowledge.DocumentBusy:
                # Count only confirmed path contention, across ordinary polling and restarts.
                route["edition_busy"]=route.get("edition_busy",0)+1
                ensure(route["edition_busy"]<3,"api.operation_failed")
                db.execute("UPDATE occurrences SET route=? WHERE id=? AND issue=? AND route=?",
                           (json.dumps(route),r["id"],r["issue"],r["route"]))
                db.commit()
                return
    if result=="cancelled" or contributor or route.get("models") and result!="done":body=""
    # A review or a blockage is not a final publication. Keep watching the
    # original issue, retaining the original destination even after a rebind.
    waiting=result in ("blocked","in_review")
    if result=="in_review":body=""
    notice=r["notices"]
    stamp=key(body)
    if body and stamp!=route.get("last_notice"):
        notice=delivery.enqueue(db,"schedule-"+r["id"]+"-"+stamp,route.get("destination"),body)
        route["last_notice"]=stamp
    detail="api.report_model_failed" if route.get("models") and result in ("cancelled","blocked") else None
    db.execute("""UPDATE occurrences SET state=?,document=?,notices=?,detail=?,route=?,
                  payload=CASE WHEN ? THEN payload ELSE NULL END WHERE id=?""",
               (result,uri,notice,detail,json.dumps(route) if waiting else None,waiting,r["id"]))
    db.commit()
    if result=="done" and route.get("learningEpoch"):
        import autolearn
        stamp=autolearn.ticket(studio.config(db))
        if route["learningEpoch"]==stamp[0]:
            autolearn.submit(db,stamp,"owner","scheduledWork",r["name"]+" · "+r["issue"],
                             r["payload"] or r["name"],full_answer)
            db.commit()

def failure(db,row,reason,ambiguous=False):
    db.rollback()
    db.execute("UPDATE occurrences SET state=?,detail=?,payload=NULL,route=NULL WHERE id=?",
               ("unconfirmed" if ambiguous else "failed",reason,row["id"]))
    db.commit()

def process(db,kind="agent"):
    # Only consume claimed native fires. Hermes owns the clock.
    queued=db.execute("""SELECT * FROM occurrences WHERE state='queued' AND kind=?
                         ORDER BY created,rowid LIMIT 20""",(kind,)).fetchall()
    for r in queued:
        if not db.execute("UPDATE occurrences SET state='working' WHERE id=? AND state='queued'",(r["id"],)).rowcount:
            db.commit()
            continue
        db.commit()
        try:dispatch(db,r)
        except studio.Issue as exc:failure(db,r,str(exc))
        except HTTPError:failure(db,r,"api.plan_rejected")
        except Exception:failure(db,r,"api.plan_worker",r["kind"]!="backup")
    if len(queued)==20:WORK[kind].set()
    if kind=="backup":return
    waiting=db.execute("""SELECT * FROM occurrences WHERE state IN ('assigned','blocked','in_review')
                       AND route IS NOT NULL ORDER BY created""").fetchall()
    if not waiting:return
    c=locker.vault("paperclip-hermes")
    # Paperclip serves the small index projection by issue ID. Read full
    # comments only at a transition that could have produced an answer.
    for start in range(0,len(waiting),50):
        batch=waiting[start:start+50]
        ids=",".join(r["issue"] for r in batch)
        progress={i["id"]:i["status"] for i in portal.work(c,ids=ids,limit=len(batch))}
        for r in batch:
            status=progress.get(r["issue"])
            if status in portal.ACTIVE-{"blocked","in_review"}:
                if r["state"]!="assigned":
                    db.execute("UPDATE occurrences SET state='assigned' WHERE id=?",(r["id"],))
                    db.commit()
                continue
            if r["state"]==status:continue
            try:collect(db,r,c)
            except studio.Issue as exc:failure(db,r,str(exc))
            except HTTPError as exc:
                if exc.code in (403,404):failure(db,r,"api.plan_missing")
            except (OSError,KeyError,ValueError):db.rollback()

def launch(connect):
    with connect() as db:
        schema(db)
        db.execute("UPDATE occurrences SET state='unconfirmed',detail='api.plan_restart',payload=NULL,route=NULL WHERE state='working'")
    def watch(kind,wake):
        while True:
            wake.clear()
            try:
                with connect() as db:process(db,kind)
            except Exception:print("Plan receipt unavailable",flush=True)
            wake.wait(8 if kind=="agent" else 60)
    for kind,wake in WORK.items():
        threading.Thread(target=watch,args=(kind,wake),name="occurrence-"+kind,daemon=True).start()

def editions(db,day,tz,job="",document=None):
    """Read occurrence evidence. A later plan edit cannot change a recorded edition day."""
    sql="""SELECT o.id,o.job,o.instant,o.issue,o.state,o.document,o.detail,o.notices,o.edition_day,
                  coalesce(o.route,p.route) AS route,o.route IS NULL AS inferred
           FROM occurrences o LEFT JOIN plan_routes p ON p.job=o.job WHERE o.kind='agent' """
    if document:
        # Keep an explicitly selected report distinct from today's newest namesake.
        receipt=publication_record(db,document=document)
        ensure(receipt and receipt["issue"],"api.invalid")
        rows=db.execute(sql+"AND o.document=? AND o.state='done' AND o.id=?",(document,receipt["id"]))
    else:
        sql+="""AND (o.edition_day=? OR
                    (o.edition_day IS NULL AND date(o.instant) BETWEEN date(?,'-1 day') AND date(?,'+1 day')))
                 AND (?='' OR o.job=?) ORDER BY o.created DESC,o.rowid DESC"""
        rows=db.execute(sql,(day.isoformat(),)*3+(job,job))
    for row in rows:
        run=dict(row)
        route=run.pop("route")
        inferred=run.pop("inferred")
        if run["edition_day"] is None:
            local=dt.datetime.fromtimestamp(portal.decode(run["instant"]),tz).date()
            if not document and local!=day:continue
            if not run["document"] and not json.loads(route or "{}").get("edition"):continue
            run.update(legacy=True,edition_day=local.isoformat())
            if inferred and not run["document"]:run["editionUnconfirmed"]=True
        yield run


def receipt_rows(db,d):
    size,offset=knowledge.page_args(d)
    where=[]
    values=[]
    if d.get("id"):
        where.append("o.job=?")
        values.append(d["id"])
    if d.get("receipt"):
        where.append("o.id=?")
        values.append(d["receipt"])
    if d.get("kind") in ("backup","agent"):
        where.append("o.kind=?")
        values.append(d["kind"])
    sql="""SELECT t.issue AS modelIssue,t.agent AS modelAgent,t.model AS selectedModel,t.contributor,o.id,o.job,o.execution,o.instant,o.name,o.kind,o.state,o.issue,o.document,
                  o.detail,o.created,o.bytes,o.checksum,f.state AS delivery,
                  CASE WHEN o.kind='backup' THEN o.route END AS inventory
           FROM occurrences o LEFT JOIN report_tasks t ON t.occurrence=o.id LEFT JOIN forwards f ON o.notices=f.id"""
    if where:sql+=" WHERE "+" AND ".join(where)
    total=db.execute("SELECT count(*) FROM occurrences o"+(" WHERE "+" AND ".join(where) if where else ""),values).fetchone()[0]
    offset=min(offset,max(0,total-1)//size*size)
    sql+=" ORDER BY o.created DESC,o.rowid DESC LIMIT ? OFFSET ?"
    rows=[dict(r) for r in db.execute(sql,(*values,size,offset))]
    for row in rows:
        meta=row.pop("inventory")
        if meta:row["inventory"]=json.loads(meta)
    return dict(items=rows,more=offset+size<total,total=total,page=offset//size+1)

def page_of_jobs(db,jobs,d):
    # The native schedule store supports one list, not offset queries. Send only
    # the selected slice and look up descriptions and assignments for that slice.
    size,offset=knowledge.page_args(d)
    state=d.get("filter","all")
    order={"busy":0,"scheduled":1,"paused":2,"terminal":3}
    ensure(state=="all" or state in order,"api.plan_input")
    running={r[0] for r in db.execute("SELECT DISTINCT job FROM occurrences WHERE state IN ('assigned','working','queued')")}
    def group(j):
        if j["id"] in running or j.get("busy") or j.get("requested"):return "busy"
        if j.get("terminal"):return "terminal"
        if j["state"]=="paused":return "paused"
        return "scheduled"
    def rank(j):
        label=group(j)
        return order[label],-portal.decode(j.get("last")) if label=="terminal" else portal.decode(j.get("next"))
    rows=sorted((j for j in jobs if state=="all" or group(j)==state),key=rank)
    offset=min(offset,max(0,len(rows)-1)//size*size)
    items=[data_for(db,row) for row in rows[offset:offset+size]]
    return dict(jobs=items,total=len(rows),more=offset+size<len(rows),page=offset//size+1)

def handle(db,action,d):
    import delivery
    schema(db)
    delivery.schema(db)
    if action=="receipts":return receipt_rows(db,d)
    if action=="backup":
        token=key("manual",uuid.UUID(d["request"]).hex)
        enqueue(db,token,"",dict(kind="backup",scopes=scopes(d)))
        return dict(id=token)
    if action=="answer":
        data=control("answer",id=d["id"],execution=d["execution"])
        if data.get("answer"):ensure(not archive.SENSITIVE.search(data["answer"]),"api.plan_secret")
        return data
    if action=="history":
        data=control("history",id=d["id"],cursor=d.get("cursor",""))
        for r in data["items"]:
            link=db.execute("SELECT id FROM occurrences WHERE job=? AND execution=?",(d["id"],r["id"])).fetchone()
            if link:r["receipt"]=link[0]
        return data
    if action=="list":
        online=ready(db)
        cfg=studio.config(db)
        jobs=control("list")["jobs"] if cfg.get("active") and cfg.get("model") else []
        limited=False
        if locker.read("knowledge-ready.json"):
            import synthesis
            try:jobs.extend(synthesis.schedules(viking.Client()))
            except (OSError,KeyError,ValueError,TypeError,RuntimeError,studio.Issue):limited=True
        page=page_of_jobs(db,jobs,d)
        return dict(**page,ready=online,zone=zone(db),channel=cfg.get("notify",""),limited=limited,
                    contact=db.execute("SELECT count(*) FROM forwards WHERE state='contact'").fetchone()[0])
    if action=="targets":return dict(members=options(db))
    if action=="update":
        ensure(ready(db),"api.plan_inactive")
        with MUTATE:
            result=change(db,d)
            db.commit()
            return result
    raise studio.Issue("api.invalid")
