"""Owner workbench MCP. Return small projections, never serialize native records or errors."""
import datetime as dt
from urllib.error import HTTPError
import hmac
import json
import re
import sqlite3
import uuid
from zoneinfo import ZoneInfo

import archive, cloud, desktop, i18n, knowledge, locker, plans, portal, studio, synthesis, vector_api, viking

UNAVAILABLE=(OSError,KeyError,TypeError,ValueError,RuntimeError,sqlite3.Error,studio.Issue,cloud.Problem)


def label(value):
    if (isinstance(value,str) and not archive.SENSITIVE.search(value)
            and not re.search(r"[\x00-\x1f\[\]<>]|https?://|[A-Za-z]:\\",value,re.I)):
        return value[:80]


def pick(row,*keys):
    return {k:row[k] for k in keys if row.get(k) is not None}


def channels(db,cfg,uid):
    live=studio.report(cfg)
    bound=cfg.get("channels",{})
    return dict(source="Hermes gateway",online=live["online"],notify=cfg.get("notify") or None,
                channels=[dict(id=k,state=live.get("live",{}).get(k,"unknown"),
                               home=bool(cfg.get("homes",{}).get(k)))
                          for k in bound if not uid or uid==k])


def team(db,cfg,uid):
    people=[]
    if uid and uid not in ("codex","hermes","grok","dot"):
        role=portal.identities(db)[0].get(uid)
        if role in ("codex","hermes"):uid=role
    if not uid or uid=="codex":
        local=desktop.listing(db)
        people.append(dict(id="codex",phase=local[0]["status"] if local else "new",
                           pairing=bool(desktop.recent(desktop.device(db,2)))))
    if not uid or uid=="hermes":
        people.append(dict(id="hermes",online=studio.report(cfg)["online"]))
    for provider in ("grok","dot"):
        if uid in ("codex","hermes","grok","dot") and uid!=provider:continue
        bots=cloud.bots(db) if provider=="grok" else []
        if not bots:
            member=cloud.member(db,provider,None)
            bots=[dict(id=member[0],name=member[1]) if member else {}]
        if uid and uid!=provider:bots=[item for item in bots if item.get("id")==uid]
        for item in bots[:12]:
            key=item.get("id","")
            try:
                state=cloud.handle(db,"state",dict(provider=provider,bot=key))
                data=pick(state,"phase","busy","hasGuide","subscribed","grokWake","queued")
            except UNAVAILABLE:
                data=dict(phase="unknown")
            people.append(dict(provider=provider,id=key or provider,name=label(item.get("name")),
                               connectionTarget=provider,**data))
    return dict(source="Paperclip bindings, desktop heartbeat, Hermes gateway",members=people,
                moreGrok=len(cloud.bots(db))>12)


def models(db,cfg,uid):
    main=cfg.get("model") or {}
    overrides=cfg.get("routes",{})
    rows=[dict(id="main",model=label(main.get("id")),provider=label(main.get("provider")))]
    for role in studio.roles:
        if role not in overrides and role not in ("workbench",uid):continue
        follow=role in cfg.get("followRoles",[]) or role=="workbench" and role not in overrides
        mode="follow" if follow else "fixed" if role in overrides else "off" if role=="fallback" else "auto"
        m=overrides.get(role) or (main if follow else {})
        rows.append(dict(id=role,mode=mode,
                         model=label(m.get("id")),provider=label(m.get("provider"))))
    try:
        status=knowledge.settings(db)
        selected=next((m for m in status["models"] if m["key"]==status["model"]),{})
        rows.append(dict(id="extract",mode=status.get("mode","fixed" if cfg.get("knowledge") else "off"),
                         model=label(status.get("modelId") or selected.get("name")),
                         **pick(status,"paused","incompatible")))
    except UNAVAILABLE:
        rows.append(dict(id="extract",state="unknown"))
    try:
        search=vector_api.status(db)
        rows.append(dict(id="search",model=label(search.get("model")),**pick(search,"stage","local")))
    except UNAVAILABLE:
        rows.append(dict(id="search",state="unknown"))
    return dict(source="Studio configuration, knowledge settings and vector worker (no inference test)",
                routes=[r for r in rows if not uid or r["id"] in ("main",uid)])


def tasks(db,cfg,uid):
    _,client=portal.identities(db)
    if not client:raise studio.Issue("api.paperclip_read")
    if not uid:
        rows=portal.work(client,limit=10)
        return dict(source="Paperclip recent issues",items=[pick(r,"id","number","status","at") for r in rows])
    ident=str(uuid.UUID(uid))
    item=portal.details(client,dict(id=ident))
    studio.ensure(item["id"]==ident,"api.invalid")
    reply=next((r for r in item["messages"] if item["agent"] and r["agent"]==item["agent"]),None)
    result=pick(item,"id","number","status","finished","at")
    result.update(source="Paperclip issue and assignee replies",assigneeReply=bool(reply))
    doc=plans.publication(db,issue=ident)
    if doc:result["report"]=article(doc)
    return result


def article(uri):
    # A publication receipt proves creation, not continued availability.
    try:
        info=viking.Client()("fs/stat",uri=uri,timeout=3)
        if info.get("uri")==uri and info.get("access")!="denied" and not info.get("isDir"):
            return dict(action="report",id=uri,source="OpenViking fs/stat",state="available")
    except UNAVAILABLE:pass
    return dict(state="availability_unknown")


def library(db,cfg,uid):
    ready=bool(locker.read("knowledge-ready.json"))
    result=dict(source="OpenViking setup and workspace settings",ready=ready,
                workbenchRecall="workbench" in cfg.get("recall",[]),learning=cfg.get("learning",[]))
    if "autoLearning" in cfg:
        result["automatic"]=bool(cfg["autoLearning"])
        result["experienceRecall"]=bool(cfg["autoLearning"] and cfg.get("knowledge"))
        result["extractionPaused"]=bool(cfg["autoLearning"] and not cfg.get("knowledge"))
    else:
        result["legacyLearning"]=bool(cfg.get("learning") or cfg.get("recall"))
    if ready and uid:
        # A reference is not a grant. Only check shared material as the workbench.
        if not result["workbenchRecall"] or not viking.path_ok(uid,knowledge.ROOTS):raise ValueError()
        info=viking.Client("workbench")("fs/stat",uri=uid,timeout=3)
        if info.get("uri")!=uid or info.get("access")=="denied":raise ValueError()
        result["sharedItem"]=pick(info,"uri","modTime","isDir")
    return result


def clock(db,uid,daily):
    jobs=[]
    if not uid.startswith("compile:"):
        for row in plans.control("list")["jobs"]:
            if uid and row["id"]!=uid:continue
            target=plans.data_for(db,row)["target"]
            if daily and not target.get("edition"):continue
            job=pick(row,"id","state","busy","requested","zone","next","last","status")
            job.update(action="schedule",kind=target["kind"],edition=bool(target.get("edition")),name=label(row.get("name")))
            if row.get("latest"):job["latestReceipt"]=pick(row["latest"],"state","created","issue")
            jobs.append(job)
    return jobs


def schedule(db,cfg,uid):
    result=dict(source="Hermes cron, Cogniva receipts and OpenViking Compile")
    try:
        jobs=clock(db,uid,False)
        result.update(jobs=jobs[:20],more=len(jobs)>20)
        if jobs and uid:
            history=plans.control("history",id=uid)
            result["runs"]=[pick(row,"status","claimed_at","finished_at","scheduled_instant")
                            for row in history["items"][:5]]
    except UNAVAILABLE:result["cronIncomplete"]=True
    if not uid or uid.startswith("compile:"):
        try:
            result["compile"]=[pick(row,"id","state","next","last") for row in synthesis.schedules(viking.Client())
                               if not uid or uid==row["id"]]
        except UNAVAILABLE:result["compileUnavailable"]=True
    return result


def notice(db,token):
    if not token:return dict(state="unknown")
    row=db.execute("SELECT state,route,changed FROM forwards WHERE id=?",(token,)).fetchone()
    if not row:return dict(state="no_matching_receipt")
    return dict(state=row["state"],channel=row["route"].partition(":")[0],updated=row["changed"],
                sameDestination=row["route"]==studio.destination(studio.config(db)))


def briefing(db,tz,today):
    # Compile is a separate, manually forwarded product. Do not associate an agent
    # run, automatic push or an older version's receipt with this document.
    if not locker.read("knowledge-ready.json"):return dict(ready=False)
    client=viking.Client()
    config=synthesis.saved(client,"briefing")
    result=dict(source="OpenViking Compile",configured=bool(config),forwarding="manual")
    if config:
        result.update(pick(config,"auto_update","next_triggered_slot"))
        try:result["runs"]=[pick(r,"status","time","end") for r in synthesis.history(client,config)[:3]]
        except UNAVAILABLE:result["runsUnavailable"]=True
    root=knowledge.shelves("owner")["briefing"]
    try:page=client.ls(root,limit=10,sort_by="mtime",sort_order="desc",timeout=3)
    except HTTPError as exc:
        if exc.code==404 and not config:return dict(result,recentToday=[])
        return dict(result,outputsUnavailable=True)
    except UNAVAILABLE:return dict(result,outputsUnavailable=True)
    result.update(recentToday=[],more=page["has_more"])
    for row in page["result"]:
        uri=row["uri"]
        if (row.get("isDir") or row.get("access")=="denied" or not viking.path_ok(uri,[root])
                or not uri.endswith(".md") or not label(uri)):continue
        try:
            modified=dt.datetime.fromisoformat(row["modTime"])
            if not modified.tzinfo:raise ValueError()
        except (TypeError,KeyError,ValueError):
            result["timestampsIncomplete"]=True
            continue
        if modified.astimezone(tz).date()!=today:continue
        item=dict(action="report",id=uri,modified=row["modTime"])
        result["recentToday"].append(item)
        if studio.destination(studio.config(db)):
            try:
                import delivery
                tag=knowledge.detail(db,client,"owner",uri).get("deliveryTag")
                if tag:item["currentVersionAndDestination"]=notice(db,delivery.code("briefing-"+tag))
            except UNAVAILABLE:item["currentVersionAndDestination"]=dict(state="unknown")
        if len(result["recentToday"])==3:
            result["more"]=True
            break
    return result


def report(db,cfg,uid):
    zone=plans.zone(db)
    tz=ZoneInfo(zone)
    now=dt.datetime.fromtimestamp(studio.now(),tz)
    today=now.date()
    selected=None
    if uid.startswith("viking://"):
        studio.ensure(viking.path_ok(uid,[viking.LIBRARY]) and plans.publication(db,document=uid),"api.invalid")
        selected=uid
        uid=db.execute("SELECT job FROM occurrences WHERE document=? AND state='done'",(uid,)).fetchone()[0] or ""
    result=dict(source="Hermes cron, Cogniva occurrences and forwards",zone=zone,now=now.isoformat(),
                currentNotify=cfg.get("notify") or None,
                evidence="sent = sender accepted only, receipt by recipient unknown. contact = Weixin needs a new message. "
                         "A schedule or a successful trigger alone is not a publication. Never resend or regenerate.")
    try:
        jobs=clock(db,uid,True)
        result.update(plans=jobs[:12],morePlans=len(jobs)>12)
    except UNAVAILABLE:result["plansUnavailable"]=True
    # Use the original edition date. Older databases only have the occurrence instant
    # and occasionally the active route. A current plan alone is weak evidence.
    sql="""SELECT o.id,o.job,o.instant,o.issue,o.state,o.document,o.detail,o.notices,o.edition_day,
                  coalesce(o.route,p.route) AS route,o.route IS NULL AS inferred
           FROM occurrences o LEFT JOIN plan_routes p ON p.job=o.job
           WHERE o.kind='agent' AND (o.edition_day=? OR
                 (o.edition_day IS NULL AND date(o.instant) BETWEEN date(?,'-1 day') AND date(?,'+1 day')))
             AND (?='' OR o.job=?) ORDER BY o.created DESC,o.rowid DESC"""
    result["today"]=[]
    for r in db.execute(sql,(today.isoformat(),)*3+(uid,uid)):
        if selected and r["document"]!=selected:continue
        run=pick(dict(r),"job","instant","state","issue")
        if r["edition_day"] is None:
            if dt.datetime.fromtimestamp(portal.decode(r["instant"]),tz).date()!=today:continue
            if not r["document"] and not json.loads(r["route"] or "{}").get("edition"):continue
            run["legacy"]=True
            if r["inferred"] and not r["document"]:run["editionUnconfirmed"]=True
        if len(result["today"])>=12:
            result["moreRuns"]=True
            break
        if r["detail"] and r["detail"] in i18n.packs().get("en",{}).get("messages",{}):
            run["reason"]={lang:i18n.text(lang,r["detail"]) for lang in ("zh-CN","en")}
        doc=r["document"]
        if doc and r["issue"] and plans.publication(db,document=doc)==r["issue"]:
            run["publication"]=article(doc)
            run["delivery"]=notice(db,r["notices"]) if r["notices"]!="" else dict(state="no_push_destination_at_run")
        elif r["notices"]:run["progressNotice"]=notice(db,r["notices"])
        result["today"].append(run)
    if cfg.get("notify"):
        try:result["currentChannel"]=channels(db,cfg,cfg["notify"])
        except UNAVAILABLE:result["currentChannel"]=dict(state="unknown")
    if not selected and (not uid or uid=="compile:briefing"):
        try:result["briefing"]=briefing(db,tz,today)
        except UNAVAILABLE:result["briefing"]=dict(state="unknown")
    return result


READERS={"report":report,"team":team,"task":tasks,"schedule":schedule,
         "channels":channels,"model":models,"library":library}

TOOL=dict(name="workspace_status",annotations=dict(readOnlyHint=True,destructiveHint=False),
          description="Read Cogniva status on demand. report: today's daily editions, plans, runs, output and delivery. "
          "team: connections and pending authorizations. task: Paperclip results. schedule: cron and compile. "
          "channels: notification status. model: actual assignments and follow mode. library: knowledge setup and shared item. "
          "Use action with its id only if available on the page. Use team with connectionTarget for setup. "
          "Use task with an issue UUID for progress. Missing or unavailable evidence is not a negative result.",
          inputSchema=dict(type="object",required=["topic"],additionalProperties=False,properties={
              "topic":dict(type="string",enum=list(READERS)),
              "id":dict(type="string",description="Optional exact schedule ID (or today’s edition URI for report), provider or member ID, issue UUID, channel, model role or shared URI.")}))


def call(db,params):
    args=params.get("arguments",{})
    if (params.get("name")!=TOOL["name"] or not isinstance(args,dict)
            or set(args)-{"topic","id"} or not isinstance(args.get("topic"),str)
            or args["topic"] not in READERS):raise ValueError()
    uid=args.get("id","")
    if not isinstance(uid,str) or len(uid)>360 or re.search(r"[\x00-\x1f\[\]]",uid):raise ValueError()
    db.execute("PRAGMA query_only=ON")
    cfg=studio.config(db)
    if not cfg.get("active") or not cfg.get("model"):raise ValueError()
    return dict(action=args["topic"],**READERS[args["topic"]](db,cfg,uid))


def upstream(env,start,connect):
    # Stateless Streamable HTTP. Unlike the team gateway there is no role selector,
    # delegation or passthrough. Never send a backend exception to the model.
    headers=[("Content-Type","application/json"),("Cache-Control","no-store")]
    auth=env.get("HTTP_AUTHORIZATION","").encode()
    if not hmac.compare_digest(auth,("Bearer "+locker.status_key(locker.workbench_key())).encode()):
        start("403 Forbidden",headers)
        return [b""]
    size=int(env.get("CONTENT_LENGTH") or 0)
    if env["REQUEST_METHOD"]!="POST":
        start("405 Method Not Allowed",headers)
        return [b""]
    if not 0<size<=8192:
        start("400 Bad Request",headers)
        return [b""]
    req=json.loads(env["wsgi.input"].read(size))
    if not isinstance(req,dict) or req.get("jsonrpc")!="2.0":raise ValueError()
    if "id" not in req:
        start("202 Accepted",headers)
        return [b""]
    response=dict(jsonrpc="2.0",id=req["id"])
    method=req.get("method")
    params=req.get("params") or {}
    if not isinstance(params,dict):raise ValueError()
    if method=="initialize":
        response["result"]=dict(protocolVersion=params["protocolVersion"],capabilities={"tools":{}},
                                serverInfo={"name":"workspace","version":"1"})
    elif method=="ping":response["result"]={}
    elif method=="tools/list":response["result"]=dict(tools=[TOOL])
    elif method=="tools/call":
        try:
            with connect() as db:data=call(db,params)
            response["result"]=dict(content=[dict(type="text",text=json.dumps(data,ensure_ascii=False))])
        except Exception:
            response["result"]=dict(isError=True,content=[dict(type="text",text="Status unavailable. No conclusion or change.")])
    else:response["error"]=dict(code=-32601,message="Method not found")
    start("200 OK",headers)
    return [json.dumps(response).encode()]
