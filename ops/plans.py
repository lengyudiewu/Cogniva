"""Hermes owns dates and triggers. Local rows link a native occurrence to its authorized action."""
import calendar
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib
import json
import re
import threading
import time
import uuid
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

import archive, autolearn, desktop, knowledge, locker, portal, studio, team, viking
from studio import ensure
from hermes_control import control

MUTATE=threading.Lock()
# Native OVPack exports may take minutes. Keep one exporter and let
# Paperclip accept and return assignments independently of that work.
WORK={kind:threading.Event() for kind in ("agent","backup")}
SCOPES=("knowledge","history","memory","compiled","resources","settings")

def schema(db):
    desktop.report_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS plan_routes(
        ref TEXT PRIMARY KEY, job TEXT UNIQUE, route TEXT NOT NULL, retired INTEGER DEFAULT 0)""")
    # Only the pending route and hashes survive a lost native acknowledgement.
    db.execute("""CREATE TABLE IF NOT EXISTS plan_writes(
        request TEXT PRIMARY KEY, ref TEXT NOT NULL, intent TEXT NOT NULL, proof TEXT,
        route TEXT, job TEXT)""")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS plan_pending ON plan_writes(ref) WHERE route IS NOT NULL")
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
    db.execute("CREATE INDEX IF NOT EXISTS occur_assignment ON occurrences(issue) WHERE issue IS NOT NULL")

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

def zone(db):
    return db.execute("SELECT zone FROM owner WHERE id=1").fetchone()[0] or "UTC"

def timing(data,tz,row=None):
    cadence=data["repeat"]
    if cadence=="cron":
        expression=data.get("expression","")
        parts=expression.split()
        ensure(len(expression)<=128 and len(parts)==5 and
               all(re.fullmatch(r"[A-Za-z0-9*,/-]+",part) for part in parts),"api.plan_cron")
        return " ".join(parts)
    value=data["time"]
    ensure(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",value),"api.plan_time")
    h,m=map(int,value.split(":"))
    if cadence=="once":
        at=dt.datetime.fromisoformat(data["date"]+"T"+value)
        zone=ZoneInfo((row or {}).get("zone") or tz)
        earliest=time.time()+2
        saved=(row or {}).get("schedule") or {}
        if saved.get("kind")=="once" and saved.get("run_at"):
            old=dt.datetime.fromisoformat(saved["run_at"]).astimezone(zone)
            if old.replace(tzinfo=None,second=0,microsecond=0)==at:
                ensure(old.timestamp()>earliest,"api.plan_time")
                return old.isoformat()
        # The same wall time can occur twice when clocks go back.
        for fold in (0,1):
            local=at.replace(tzinfo=zone,fold=fold)
            when=local.timestamp()
            if when>earliest and dt.datetime.fromtimestamp(when,zone).replace(tzinfo=None)==at:
                return local.isoformat()
        raise studio.Issue("api.plan_time")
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

def options(db,*,listing=False,include_offline=False):
    # Show offline, still-authorized bindings for retained selections only.
    ids,c=portal.identities(db)
    ensure(c,"api.paperclip_read")
    offline=listing or include_offline
    eligible={m["id"]:m["adapter"] for m in team.members(db,adapters=True,include_offline=offline)}
    roster=portal.roster(db,ids,{},[],False)
    result=[]
    for m in roster:
        uid=m["id"]
        if uid not in eligible:continue
        unavailable=m["status"] in ("offline","unknown")
        entry=dict(id=uid,name=m["name"],role=m["role"])
        if unavailable:
            if not offline or m["role"] not in ("codex","hermes"):continue
            entry["available"]=False
        if uid==c["agent"] and m["role"]=="codex":
            device=desktop.device(db)
            if not device:continue
            entry["binding"]=desktop.avatar_id(device)
            if eligible[uid]=="http" and not unavailable:
                models=desktop.team_models(device)
                if models:entry["models"]=models
        result.append(entry)
    if listing:
        known=bool(roster) or any(role in ('dot','grok') for role in ids.values())
        return dict(members=result,unavailable=known and not any(p.get("available",True) for p in result))
    return result


def route_members(route):
    return [route["agent"],*route["partners"]]


def check_binding(saved,member):
    # The native Codex agent ID survives changing the paired computer.
    binding=saved.get("bindings",{}).get(member["id"])
    ensure(not binding or binding==member.get("binding"),"api.plan_member")
    return binding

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

def spec(db,d,row=None):
    previous=row and row["target"]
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
        eligible={p["id"]:p for p in options(db,include_offline=previous is not None)}
        target=d["agent"]
        partners=sorted({p for p in d.get("partners","").split(",") if p})
        ensure(target in eligible and target not in partners and set(partners)<=eligible.keys(),"api.plan_member")
        route=dict(kind=kind,agent=target,partners=partners,edition=d.get("edition")=="1",
                   lang="en" if d.get("lang")=="en" else "zh")
        saved=previous or {}
        bindings={}
        for uid in route_members(route):
            member=eligible[uid]
            saved_binding=check_binding(saved,member)
            if not member.get("available",True):
                retained=saved.get("agent")==uid if uid==target else uid in saved.get("partners",[])
                ensure(retained and (not member.get("binding") or saved_binding),"api.plan_member")
                if value:=saved.get("models",{}).get(uid):
                    eligible[uid]={**member,"models":[value]}
            if member.get("binding"):
                bindings[uid]=member["binding"]
        if bindings:route["bindings"]=bindings
        if route["edition"]:
            ensure(d["repeat"]!="cron","api.plan_cron")
            route["period"]=d["repeat"]
        route["notify"]=d.get("notify","")
        if route["notify"]:ensure(route["notify"]==notification(db),"api.plan_channel")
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
    tz=zone(db)
    ensure(d.get("zone",tz)==tz,"api.plan_zone")
    return route,dict(name=name,prompt=text,expression=timing(d,tz,row))

def notice_context(db):
    import delivery
    value=delivery.address(db) or ""
    channel,_,recipient=value.partition(":")
    return dict(channel=channel,notify=key("notify",value) if channel and recipient else "")

def notification(db):
    return notice_context(db)["notify"]

def proof(name,prompt,expression):
    # Hermes may normalize one-off times to a different ISO offset.
    if re.match(r"^\d{4}-\d{2}-\d{2}T",expression):
        expression=dt.datetime.fromisoformat(expression).timestamp()
    return key(name,prompt,expression)

def native_proof(row):
    schedule=row.get("schedule") or {}
    expression=schedule.get("run_at") if schedule.get("kind")=="once" else schedule.get("expr")
    if expression:return proof(row["name"],row["prompt"],expression)

def reconcile(db,row):
    """Only attach a pending assignment when Hermes read back that exact plan."""
    ref=row["ref"]
    pending=db.execute("SELECT * FROM plan_writes WHERE ref=? AND route IS NOT NULL",(ref,)).fetchone()
    if not pending:return
    ensure(not pending["job"] or pending["job"]==row["id"],"api.plan_proof")
    ensure(native_proof(row)==pending["proof"],"api.plan_unconfirmed")
    if pending["job"]:
        changed=db.execute("UPDATE plan_routes SET route=? WHERE ref=? AND job=? AND retired=0",
                           (pending["route"],ref,row["id"])).rowcount
        ensure(changed,"api.plan_missing")
    else:
        db.execute("INSERT INTO plan_routes(ref,job,route) VALUES(?,?,?)",(ref,row["id"],pending["route"]))
    db.execute("UPDATE plan_writes SET route=NULL,job=? WHERE request=?",(row["id"],pending["request"]))
    db.commit()

def data_for(db,row):
    if row.get("target",{}).get("kind")=="compile":return row
    record=db.execute("SELECT route FROM plan_routes WHERE job=? AND ref=? AND retired=0",
                      (row["id"],row["ref"])).fetchone() if row["ref"] else None
    target=json.loads(record[0]) if record else dict(kind="native")
    expected=target.pop("_proof",None)
    if record and not expected:row["needsReview"]=True
    if row["ref"] and (not record or expected and expected!=native_proof(row)):
        row["unconfirmed"]=True
    elif row["ref"] and db.execute("SELECT 1 FROM plan_writes WHERE ref=? AND route IS NOT NULL",(row["ref"],)).fetchone():
        row["pendingEdit"]=True
    if target.get("notify") and target["notify"]!=notification(db):
        target.update(notify="",detached=True)
    row["target"]=target
    row["revision"]=key(row["id"],row["ref"],row.get("name"),row.get("prompt"),row.get("schedule"),
                        row.get("zone"),bool(row.get("needsReview")),target)
    latest=db.execute("SELECT id,state,issue,created,document FROM occurrences WHERE job=? ORDER BY created DESC,rowid DESC LIMIT 1",
                      (row["id"],)).fetchone()
    if latest:row["latest"]=dict(latest)
    return row

def save(db,d,row=None):
    request=uuid.UUID(d["request"]).hex
    ref=row["ref"] if row else request
    intent=key(sorted(d.items()))
    prior=db.execute("SELECT * FROM plan_writes WHERE request=?",(request,)).fetchone()
    if prior:
        ensure(prior["intent"]==intent and prior["ref"]==ref,"api.plan_changed")
        if not prior["route"]:
            ensure(db.execute("SELECT 1 FROM plan_routes WHERE ref=? AND retired=0",(ref,)).fetchone(),
                   "api.plan_missing")
            return dict(id=prior["job"])
    if row:
        ensure(d.get("revision",None if row.get("needsReview") else row["revision"])==row["revision"],"api.plan_changed")
        ensure(not row.get("busy") and not row.get("requested"),"api.plan_busy")
        ensure(not row.get("terminal"),"api.plan_input")
    route,params=spec(db,d,row)
    expected=route["_proof"]=proof(**params)
    if row:ensure(route["kind"]==row["target"]["kind"],"api.plan_input")
    if prior:
        ensure(prior["proof"]==expected and json.loads(prior["route"])==route,"api.plan_changed")
    else:
        if not row:
            ensure(not db.execute("SELECT 1 FROM plan_routes WHERE ref=?",(ref,)).fetchone(),"api.plan_changed")
        # An interrupted edit that left the old native plan intact can be superseded.
        if row:
            ensure(not row.get("unconfirmed"),"api.plan_unconfirmed")
            db.execute("DELETE FROM plan_writes WHERE ref=? AND route IS NOT NULL",(ref,))
        db.execute("INSERT INTO plan_writes VALUES(?,?,?,?,?,?)",
                   (request,ref,intent,expected,json.dumps(route),row["id"] if row else None))
        if row and native_proof(row)==expected:
            # Only the assignee, model or delivery policy changed.
            reconcile(db,row)
            return dict(id=row["id"])
        db.commit()
    args=dict(id=row["id"]) if row else dict(retry=bool(prior))
    try:
        if d["repeat"]=="cron":args["custom_cron"]=True
        result=control(d["op"],ref=ref,**params,**args)
    except studio.Issue as exc:
        if not prior and str(exc) in ("api.plan_busy","api.plan_input","api.plan_expired_once","api.plan_missing","api.plan_cron"):
            db.execute("DELETE FROM plan_writes WHERE request=? AND route IS NOT NULL",(request,))
            db.commit()
        raise
    ensure(result.get("ref")==ref,"api.plan_proof")
    reconcile(db,result)
    return dict(id=result["id"])

def change(db,d):
    op=d["op"]
    if op=="create":return save(db,d)
    ident=d["id"]
    if op=="edit":
        row=control("get",id=ident)
        if not row["ref"]:
            if d.get("revision"):ensure(d["revision"]==data_for(db,row)["revision"],"api.plan_changed")
            tz=zone(db)
            ensure(d.get("zone",tz)==tz,"api.plan_zone")
            args={"custom_cron":True} if d["repeat"]=="cron" else {}
            return control("edit",id=ident,expression=timing(d,tz,row),**args)
        pending=db.execute("SELECT proof FROM plan_writes WHERE ref=? AND route IS NOT NULL",(row["ref"],)).fetchone()
        if pending and pending[0]==native_proof(row):reconcile(db,row)
        return save(db,d,data_for(db,row))
    ensure(op in ("pause","resume","trigger","remove"),"api.plan_input")
    revision=d.get("revision")
    ensure(revision,"api.plan_changed")
    if op=="trigger":
        ensure(d.get("request"),"api.plan_input")
        token=uuid.UUID(d["request"]).hex
        intent=key("trigger",ident,revision)
        prior=db.execute("SELECT intent,job FROM plan_writes WHERE request=?",(token,)).fetchone()
        if prior:
            ensure(prior["intent"]==intent,"api.plan_changed")
            ensure(prior["job"]==ident,"api.plan_worker")
            return dict(id=ident,requested=True)
    current=data_for(db,control("get",id=ident))
    ensure(current["revision"]==revision,"api.plan_changed")
    if op in ("trigger","resume"):ensure(not current.get("needsReview"),"api.plan_unconfirmed")
    if op=="trigger":
        ensure(not current.get("unconfirmed") and not current.get("pendingEdit"),"api.plan_changed")
        ensure(not current.get("requested") and not current.get("busy") and
               not db.execute("SELECT 1 FROM occurrences WHERE job=? AND state IN ('queued','working','assigned')",(ident,)).fetchone(),"api.plan_busy")
        # Hermes assigns its own run ID later. A lost acknowledgement cannot
        # safely be reconstructed from another run of the same periodic job.
        db.execute("INSERT INTO plan_writes(request,ref,intent) VALUES(?,?,?)",(token,ident,intent))
        db.commit()
    result=control(op,id=ident)
    if op=="trigger":
        ensure(result.get("id")==ident and result.get("requested"),"api.plan_worker")
        db.execute("UPDATE plan_writes SET job=? WHERE request=?",(ident,token))
    if op=="remove":
        db.execute("UPDATE plan_routes SET retired=1 WHERE job=?",(ident,))
        db.execute("DELETE FROM plan_writes WHERE job=? AND route IS NOT NULL",(ident,))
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
        address=delivery.address(db)
        selected=route.get("notify")
        route=dict(route,destination=address if selected and selected==key("notify",address) else "",
                   zone=zone(db),author=portal.identities(db)[0].get(route["agent"],"agent"))
        if not autolearn.excluded(name,prompt):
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
        if not row:
            # Lost create response. Locate only a unique, already persisted native job.
            pending=db.execute("SELECT 1 FROM plan_writes WHERE ref=? AND route IS NOT NULL",(ref,)).fetchone()
            ensure(pending,"api.plan_missing")
            matches=[j for j in control("list")["jobs"] if j["ref"]==ref]
            ensure(len(matches)==1,"api.plan_proof")
            reconcile(db,matches[0])
            row=db.execute("SELECT job,route FROM plan_routes WHERE ref=? AND retired=0",(ref,)).fetchone()
        receipt=control("check",id=row["job"],ref=ref)
        if db.execute("SELECT 1 FROM plan_writes WHERE ref=? AND route IS NOT NULL",(ref,)).fetchone():
            reconcile(db,receipt)
            row=db.execute("SELECT job,route FROM plan_routes WHERE ref=? AND retired=0",(ref,)).fetchone()
        route=json.loads(row["route"])
        expected=route.pop("_proof",None)
        ensure(expected and native_proof(receipt)==expected,"api.plan_unconfirmed")
        stamp=dt.datetime.fromisoformat(receipt["instant"])
        ensure(stamp.tzinfo is not None,"api.plan_proof")
        ident=key(row["job"],stamp.astimezone(dt.timezone.utc).isoformat())
        inserted=enqueue(db,ident,receipt["name"],route,row["job"],receipt["execution"],
                         receipt["instant"],receipt["prompt"])
    return dict(accepted=True,duplicate=not inserted)

def edition(day,lang,period="daily"):
    if period!="daily":
        return {"weekly":"周报","monthly":"月报","once":"专刊"}[period] if lang!="en" else {
            "weekly":"Weekly","monthly":"Monthly","once":"Special"}[period]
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
        title=name+" · "+edition(day,lang,route.get("period","daily"))+" · "+day.isoformat()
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
    ensure(all(uid in available for uid in route_members(route)),"api.plan_member")
    for uid in route_members(route):check_binding(route,people[uid])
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
    ensure(record["state"]=="queued","api.plan_restart")
    fields=dict(title=record["name"][:90],description=prompt,status="todo",assigneeAgentId=target,
                allowDuplicate=True,idempotencyKey="report-"+key(record["id"],target))
    if models:
        ensure(not db.execute("SELECT 1 FROM report_tasks WHERE occurrence=?",(record["id"],)).fetchone(),
               "api.plan_restart")
        fields["assigneeAdapterOverrides"]=dict(adapterConfig=dict(payloadTemplate=dict(cognivaReport=record["id"])))
    issue=desktop.pc(actor,"companies/"+actor["company"]+"/issues",fields)
    ensure(isinstance(issue,dict),"api.plan_worker")
    ensure(not issue.get("deduplicated"),"api.plan_rejected")
    uid=issue.get("id")
    ensure(isinstance(uid,str) and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",uid),"api.plan_worker")
    required=dict(id=uid,companyId=actor["company"],createdByAgentId=actor["agent"],assigneeAgentId=target,
                  title=fields["title"],description=prompt)
    def matches(row):
        return (isinstance(row,dict) and not any(row.get(k) for k in ("createdByUserId","parentId","hiddenAt","deletedAt","deduplicated"))
                and all(row.get(k,v)==v for k,v in required.items()))
    ensure(matches(issue),"api.plan_worker")
    if not required.keys()<=issue.keys():
        issue=desktop.pc(actor,"issues/"+uid)
        ensure(matches(issue) and required.keys()<=issue.keys(),"api.plan_worker")
    ensure(not db.execute("SELECT 1 FROM occurrences WHERE issue=? UNION ALL SELECT 1 FROM report_tasks WHERE issue=?",
                          (uid,uid)).fetchone(),"api.plan_worker")
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone():
        ensure(not db.execute("SELECT 1 FROM jobs WHERE issue=? AND coalesce(origin,'web')!='team'",(uid,)).fetchone(),
               "api.plan_worker")
    if models:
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
    title=record["name"]+" · "+edition(day,route["lang"],route.get("period","daily"))+" · "+day.isoformat()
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
    if issue["agent"]!=assignee or issue.get("id",r["issue"])!=r["issue"]:
        raise studio.Issue("api.plan_member")
    result=issue["status"]
    reply=next((m for m in issue["messages"] if m["agent"]==assignee),{})
    body=reply.get("body","")
    moment=issue.get("finished") or issue.get("at")
    if result=="blocked" and portal.decode(reply.get("at"))<portal.decode(issue.get("at")):
        body=""
    if result=="done" and body:
        # Do not adopt a progress comment just because it is the last message.
        # portal.details only carries an id on an authenticated native run.
        # Its latestRequest bounds run start, not the later issue completion.
        request=issue.get("latestRequest")
        verified=bool(reply.get("id") and request and portal.decode(reply.get("at"))>=portal.decode(request)>0)
        stale=not verified and portal.decode(reply.get("at"))<portal.decode(moment)
        seen=route.get("progress")==key(body,reply.get("at"))
        if stale or seen:
            body=""
            if not request and moment and issue.get("id")==r["issue"]:
                native=dict(id=r["issue"],assigneeAgentId=assignee,status=result,companyId=c["company"])
                try:
                    summary=portal.cloud.run_reply(lambda path:desktop.pc(c,path),native,moment)
                except HTTPError as exc:
                    if exc.code not in (403,404):raise
                    summary=None
                if summary and portal.decode(summary.get("at"))>=portal.decode(moment):
                    body=summary["body"]
    if result in ("blocked","in_review") and body:route["progress"]=key(body,reply.get("at"))
    if result=="blocked" and not body:route.pop("progress",None)
    full_answer=body
    uri=None
    if result=="done":
        if not body:
            # A status can arrive before the agent's final comment.
            if time.time()-portal.decode(moment)<120:return
            failure(db,r,"api.plan_reply",True)
            return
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
            if autolearn.excluded(payload):route.pop("learningEpoch",None)
            route.pop("progress",None)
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
    if result=="cancelled":
        # Do not invalidate a partial batch or an uncertain/in-flight delivery.
        help_ids=set(route.get("helpNotices",[]))
        if notice:help_ids.add(notice)
        db.executemany("""UPDATE forwards SET state='cancelled',text=NULL,changed=?
                          WHERE id=? AND state IN ('waiting','contact') AND resume IS NULL""",
                       [(int(time.time()),uid) for uid in help_ids])
    stamp=key(body)
    if body and stamp!=route.get("last_notice"):
        notice=delivery.enqueue(db,"schedule-"+r["id"]+"-"+stamp,route.get("destination"),body)
        if notice and result=="blocked":route.setdefault("helpNotices",[]).append(notice)
        route["last_notice"]=stamp
    detail="api.report_model_failed" if route.get("models") and result in ("cancelled","blocked") else None
    db.execute("""UPDATE occurrences SET state=?,document=?,notices=?,detail=?,route=?,
                  payload=CASE WHEN ? THEN payload ELSE NULL END WHERE id=?""",
               (result,uri,notice,detail,json.dumps(route) if waiting else None,waiting,r["id"]))
    db.commit()
    if result=="done" and route.get("learningEpoch"):
        stamp=autolearn.ticket(studio.config(db))
        if route["learningEpoch"]==stamp[0]:
            autolearn.submit(db,stamp,"owner","scheduledWork",r["name"]+" · "+r["issue"],
                             r["payload"] or r["name"],full_answer)
            db.commit()

# Keep the original export seal private until parcels can verify and publish it.
SEALED="""kind='backup' AND json_type(CASE WHEN json_valid(route) THEN route END,'$.sealed')='object'"""

def failure(db,row,reason,ambiguous=False):
    db.rollback()
    db.execute(f"""UPDATE occurrences SET state=CASE WHEN {SEALED} THEN 'unconfirmed' ELSE ? END,
                    detail=?,payload=NULL,route=CASE WHEN {SEALED} THEN route END
                    WHERE id=? AND state NOT IN ('done','cancelled')""",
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
        except studio.Issue as exc:failure(db,r,str(exc),str(exc)=="api.plan_worker")
        except HTTPError as exc:
            if exc.code>=500 or exc.code in (408,425):failure(db,r,"api.plan_worker",True)
            else:failure(db,r,"api.plan_rejected")
        except Exception:failure(db,r,"api.plan_worker",True)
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
            if r["state"]==status and (status!="blocked" or json.loads(r["route"]).get("progress")):continue
            try:collect(db,r,c)
            except studio.Issue as exc:failure(db,r,str(exc))
            except HTTPError as exc:
                if exc.code in (403,404):failure(db,r,"api.plan_missing")
            except (OSError,KeyError,ValueError):db.rollback()

def launch(connect):
    import parcels
    with connect() as db:
        schema(db)
        # Re-open only sealed receipts for verification, never queue a new export.
        db.execute(f"UPDATE occurrences SET state='working' WHERE state='unconfirmed' AND {SEALED}")
        db.commit()
        try:parcels.recover(db)
        except Exception:
            db.rollback()
            print("Backup recovery unavailable",flush=True)
        db.execute(f"""UPDATE occurrences SET state='unconfirmed',detail='api.plan_restart',payload=NULL,
                       route=CASE WHEN {SEALED} THEN route END WHERE state='working'""")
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
                  o.detail,o.created,o.bytes,o.checksum,f.state AS delivery,o.edition_day,
                  CASE WHEN o.kind='backup' THEN o.route END AS inventory
           FROM occurrences o LEFT JOIN report_tasks t ON t.occurrence=o.id LEFT JOIN forwards f ON o.notices=f.id"""
    if where:sql+=" WHERE "+" AND ".join(where)
    total=db.execute("SELECT count(*) FROM occurrences o"+(" WHERE "+" AND ".join(where) if where else ""),values).fetchone()[0]
    offset=min(offset,max(0,total-1)//size*size)
    sql+=" ORDER BY o.created DESC,o.rowid DESC LIMIT ? OFFSET ?"
    rows=[dict(r) for r in db.execute(sql,(*values,size,offset))]
    for row in rows:
        day=row.pop("edition_day")
        row["edition"]=bool(day or row["document"]) if day is not None or row["document"] else None
        if row["kind"]=="backup" and row["state"]=="done" and row["bytes"]:
            import parcels
            row["copyAvailable"]=parcels.location(row["id"]).is_file()
        meta=row.pop("inventory")
        if meta:
            row["inventory"]=json.loads(meta)
            row["inventory"].pop("sealed",None)
    return dict(items=rows,more=offset+size<total,total=total,page=offset//size+1,zone=zone(db))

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

def job_history(db,job,cursor=""):
    data=control("history",id=job,cursor=cursor)
    for row in data["items"]:
        if not row.get("id"):continue
        link=db.execute("SELECT id FROM occurrences WHERE job=? AND execution=?",(job,row["id"])).fetchone()
        if link:row["receipt"]=link[0]
    return data

def compile_jobs(*,include_activity=True):
    import synthesis
    ensure(locker.read("knowledge-ready.json"),"api.knowledge_model")
    client=viking.Client()
    drifted=[]
    items=synthesis.schedules(client,skip_drift=True,drifted=drifted)
    if not include_activity:return items,bool(drifted)
    def activity(job):
        try:
            spec=synthesis.job_spec(job["target"]["source"])
            runs=synthesis.history(client,spec)
            job["busy"]=any(run["status"] in ("pending","queued","running","cancelling") for run in runs)
        except (OSError,KeyError,ValueError,TypeError,RuntimeError,studio.Issue):
            job["unconfirmed"]=True
    if items:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(activity,items))
    return items,bool(drifted or any(j.get("unconfirmed") for j in items))

def handle(db,action,d):
    import delivery
    schema(db)
    delivery.schema(db)
    if action=="receipts":return receipt_rows(db,d)
    if action=="discard":
        import parcels
        return parcels.discard(db,d)
    if action=="context":
        return dict(zone=zone(db),**notice_context(db))
    if action=="backup":
        request=uuid.UUID(d["request"]).hex
        token=key("manual",request)
        selected=scopes(d)
        with MUTATE:
            old=db.execute("SELECT intent FROM plan_writes WHERE request=?",(request,)).fetchone()
            if old:
                ensure(old[0]==key("manual",selected),"api.plan_changed")
                return dict(id=token)
            ensure(not db.execute("SELECT 1 FROM occurrences WHERE id=?",(token,)).fetchone(),"api.plan_changed")
            db.execute("INSERT INTO plan_writes(request,ref,intent,job) VALUES(?,?,?,?)",
                       (request,token,key("manual",selected),token))
            enqueue(db,token,"",dict(kind="backup",scopes=selected))
        return dict(id=token)
    if action=="answer":
        data=control("answer",id=d["id"],execution=d["execution"])
        if data.get("answer"):ensure(not archive.SENSITIVE.search(data["answer"]),"api.plan_secret")
        return data
    if action=="history":return job_history(db,d["id"],d.get("cursor",""))
    if action=="resolve":
        with MUTATE:
            token=uuid.UUID(d["request"]).hex
            old=db.execute("SELECT * FROM plan_writes WHERE request=?",(token,)).fetchone()
            if not old:return dict(saved=False)
            ensure(old["route"] or old["job"],"api.plan_worker")
            if old["route"]:
                matching=[j for j in control("list")["jobs"] if j["ref"]==old["ref"]]
                if not matching:return dict(saved=False)
                ensure(len(matching)==1,"api.plan_proof")
                reconcile(db,matching[0])
            return dict(saved=True)
    if action=="list":
        cfg=studio.config(db)
        jobs=[]
        unavailable=[]
        errors=(OSError,KeyError,ValueError,TypeError,RuntimeError,studio.Issue)
        online=False
        # Overlap independent reads. SQLite and reconciliation stay on this thread.
        with ThreadPoolExecutor(max_workers=2) as pool:
            compiled=pool.submit(compile_jobs)
            if cfg.get("active") and cfg.get("model"):
                health=pool.submit(studio.report,cfg)
                try:
                    with MUTATE:
                        jobs=control("list")["jobs"]
                        pending={r["ref"]:r["proof"] for r in db.execute("SELECT ref,proof FROM plan_writes WHERE route IS NOT NULL")}
                        for j in jobs:
                            ref=j.get("ref")
                            if ref in pending and pending[ref]==native_proof(j):
                                reconcile(db,j)
                except errors:
                    unavailable.append("Hermes")
                    online=False
                else:
                    try:online=bool(health.result().get("online"))
                    except errors:pass
            try:
                items,partial=compiled.result()
                jobs.extend(items)
                if partial:unavailable.append("OpenViking")
            except errors:unavailable.append("OpenViking")
        page=page_of_jobs(db,jobs,d)
        return dict(**page,ready=online,zone=zone(db),**notice_context(db),
                    limited=bool(unavailable),unavailable=unavailable,
                    contact=db.execute("SELECT count(*) FROM forwards WHERE state='contact'").fetchone()[0])
    if action=="targets":return options(db,listing=True)
    if action=="update":
        ensure(ready(db),"api.plan_inactive")
        with MUTATE:
            result=change(db,d)
            db.commit()
            return result
    raise studio.Issue("api.invalid")
