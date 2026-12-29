"""Owner workbench MCP. Return small projections, never serialize native records or errors."""
import datetime as dt
from http.client import HTTPException
from urllib.error import HTTPError
import hmac
import json
import re
import sqlite3
import uuid
from zoneinfo import ZoneInfo

import public_site
import archive, cloud, desktop, i18n, knowledge, locker, plans, portal, studio, synthesis, vector_api, viking

UNAVAILABLE=(OSError,HTTPException,KeyError,TypeError,ValueError,AttributeError,RuntimeError,sqlite3.Error,studio.Issue,cloud.Problem)


def label(value):
    if (isinstance(value,str) and not archive.SENSITIVE.search(value)
            and not re.search(r"[\x00-\x1f\[\]<>]|https?://|[A-Za-z]:\\",value,re.I)):
        return value[:80]


def pick(row,*keys):
    return {k:row[k] for k in keys if row.get(k) is not None}


def gateway_status(live):
    # Revision matching and health checks belong to studio.report. Never
    # forward native failure details, profile fields or gateway credentials.
    data=pick(live,"online","failed","degraded","progress")
    stage=live.get("stage")
    if isinstance(stage,str) and re.fullmatch(r"api[.][a-z0-9_]+",stage):data["stage"]=stage
    return data


def channels(db,cfg,uid):
    """Gateway connectivity and notification destination."""
    live=studio.report(cfg)
    bound=cfg.get("channels",{})
    return dict(source="Hermes gateway",**gateway_status(live),notify=cfg.get("notify") or None,
                channels=[dict(id=k,state=live.get("live",{}).get(k,"unknown"),
                               home=bool(cfg.get("homes",{}).get(k)))
                          for k in bound if not uid or uid==k])


def server(db,cfg,uid):
    """Current site protocol and restricted connections. For HTTP offer server settings to enable HTTPS before connecting."""
    if not public_site.ENABLED:
        return dict(source="site configuration",protocol="unmanaged")
    if public_site.secure():
        return dict(source="site configuration",protocol="https")
    return dict(source="site configuration",protocol="http",requiresHTTPS=["codex",*cloud.LABELS],
                target=dict(action="server"))


def team(db,cfg,uid,*,page=1):
    """Member connections and pending approvals. Use team with the exact connectionTarget for setup, not the office ID. Clarify ambiguous matches. Never recreate an application."""
    people=[]
    # A connection target includes the provider. A plain agent UUID opens the office.
    role=None
    platform,sep,member_id=uid.partition(":")
    platforms=("codex","hermes",*cloud.LABELS)
    if sep:
        if platform not in cloud.LABELS or not member_id:raise ValueError()
        uid=member_id
    elif uid and uid not in platforms:
        role=portal.identities(db)[0].get(uid)
        if role in ("codex","hermes"):uid=role
    access=server(db,cfg,"")
    restricted=access.get("requiresHTTPS",())
    def locked(provider):
        people.append(dict(provider=provider,phase="restricted",requires="https",target=access["target"]))
    if page==1 and not sep and (not uid or uid=="codex"):
        if "codex" in restricted:
            locked("codex")
        else:
            local=desktop.listing(db)
            device=desktop.device(db)
            memory=desktop.memory_view(device,desktop.memory_model(db)) if device else {}
            people.append(dict(id="codex",**memory,connectionTarget="codex",phase=portal.desktop_phase(db,local),
                               pairing=bool(desktop.recent(desktop.device(db,2)))))
    if page==1 and not sep and (not uid or uid=="hermes"):
        try:live=gateway_status(studio.report(cfg))
        except UNAVAILABLE:live=dict(phase="unknown")
        people.append(dict(id="hermes",connectionTarget="hermes",**live))
    more=False
    for provider in cloud.LABELS:
        if sep and platform!=provider:continue
        if not sep and uid in platforms and uid!=provider:continue
        if provider in restricted:
            if not uid or platform==provider or role==provider:
                locked(provider)
            continue
        bots=cloud.bots(db) if provider=="grok" else []
        if not bots:
            member=cloud.member(db,provider,None)
            bots=[dict(id=member[0],name=member[1]) if member else {}]
        if uid and (sep or uid!=provider):bots=[item for item in bots if item.get("id")==uid]
        more|=len(bots)>12*page
        for item in bots[12*(page-1):12*page]:
            key=item.get("id","")
            try:
                state=cloud.handle(db,"state",dict(provider=provider,bot=key),include_roster=False)
                if state.get("agent") and state["agent"]!=key:raise ValueError()
                data=pick(state,"phase","busy","hasGuide","subscribed","grokWake","queued","approvalId","cleanup")
                if not data.get("phase"):data["phase"]="unknown"
            except UNAVAILABLE:
                data=dict(phase="unknown")
            people.append(dict(provider=provider,id=key or provider,name=label(item.get("name")),
                               connectionTarget=provider+(":"+key if key else ""),**data))
    return dict(source="Paperclip bindings, desktop heartbeat, Hermes gateway",members=people,page=page,moreGrok=more)


def model(db,cfg,uid):
    """Configured routes, extraction compatibility and most recent main switch if recorded. No historical claims without evidence."""
    rows=[]
    requested={uid} if uid else {"workbench",*cfg.get("routes",{})}
    for role in ("main",*studio.roles):
        if role!="main" and role not in requested:continue
        mode,m=studio.assignment(cfg,role)
        m=m or {}
        rows.append(dict(id=role,mode=mode,model=label(m.get("id")),provider=label(m.get("provider"))))
    if not uid or uid=="extract":
        try:
            mode=knowledge.model_mode(cfg)
            route=cfg.get("knowledge")
            selected=route if route and knowledge.route_active(db,cfg,route) else {}
            can_follow=bool(cfg.get("active") and knowledge.extraction_route(cfg.get("model")))
            follows=bool(mode=="follow" and cfg.get("active") and cfg.get("model"))
            rows.append(dict(id="extract",model=label(selected.get("id")),provider=label(selected.get("provider") or selected.get("native")),
                             mode=mode,paused=bool(not selected and (route or follows)),canFollow=can_follow,
                             incompatible=follows and not can_follow))
        except UNAVAILABLE:rows.append(dict(id="extract",state="unknown"))
    if not uid or uid=="search":
        try:
            search=vector_api.status(db)
            rows.append(dict(id="search",model=label(search.get("model")),**pick(search,"stage","local","available")))
        except UNAVAILABLE:rows.append(dict(id="search",state="unknown"))
    result=dict(source="Studio saved assignments, knowledge settings and vector worker (no inference test)",routes=rows)
    if not uid or uid in ("main",*studio.roles):
        try:result["gateway"]=gateway_status(studio.report(cfg))
        except UNAVAILABLE:result["gateway"]=dict(state="unknown")
    # The current mode alone cannot tell whether a binding changed on a previous switch.
    change=cfg.get("lastMainChange")
    if change:
        result["lastMainChange"]=dict(at=change["at"],extractMode=change["extractMode"],
            changedBindings=[k for k in change["changedBindings"] if k in (*studio.roles,"extract") and (not uid or uid==k)])
    return result


def task_label(row):
    data=pick(row,"id","status","at","finished","src","agent","parent")
    for key in ("number","title"):
        if text:=label(row.get(key)):data[key]=text
    return dict(data,target=dict(action="task",id=row["id"]))


def task(db,cfg,uid,*,page=1,q=""):
    """Paperclip issue ID, or q for title/number search. Use target for verified output or progress."""
    if not uid:
        data=portal.handle(db,"tasks",dict(q=q,page=page,size=10))
        return dict(source="Paperclip issues",page=page,more=data["more"],items=[task_label(r) for r in data["items"]])
    ident=str(uuid.UUID(uid))
    _,client=portal.identities(db)
    item=portal.details(client,dict(id=ident))
    studio.ensure(item["id"]==ident and portal.task_rows(db,[item]),"api.invalid")
    reply=next((r for r in item["messages"] if item["agent"] and r["agent"]==item["agent"]),None)
    result=task_label(item)
    # An assignee comment can indicate progress, never proof of delivery.
    current=bool(reply and portal.decode(reply.get("at"))>=portal.decode(item.get("latestRequest")))
    result.update(source="Paperclip issue and assignee replies",assigneeReply=current)
    if item["status"]=="done":
        doc=plans.publication(db,issue=ident)
        if doc:
            result["report"]=article(doc)
            if result["report"].get("id"):result["target"]=pick(result["report"],"action","id")
    return result


def customize(db,cfg,uid):
    """Saved portal layout only. Offer the editor for changes. No drafts or writes."""
    if uid:raise ValueError()
    layout=portal.prefs(db)
    return dict(source="Saved home preferences",target=dict(action="customize"),
                **pick(layout,"cards","sizes","counts"))


def usage(db,cfg,uid):
    """Known CNY costs and tokens for 7 days (id 1, 7 or 30). Null means no amount confirmed. Partial totals are not bills or remaining credit."""
    data=portal.handle(db,"usage",dict(days=uid or "7"))
    rows=data["rows"]
    result=pick(data,"days","missing","legacyDays","sources","paperclipMissingDays")
    result.update(source="Hermes, Cogniva and Paperclip usage",currency="CNY",target=dict(action="usage"))
    for key in ("input","output","cached","metered","share"):
        result[key]=sum(r[key] for r in rows)
    result["total"]=round(result["metered"]+result["share"],8)
    for key in ("estimated","unpriced","usageUnknown"):
        result[key]=any(r.get(key) for r in rows)
    result["partial"]=bool(data["missing"] or data["legacyDays"] or result["unpriced"] or result["usageUnknown"])
    if result["partial"]:
        usage_rows=[row for row in rows if row["agent"]!="plan"]
        if not any(row.get("priced") or not row.get("unpriced") for row in usage_rows):
            if not result["metered"]:result["metered"]=None
            if not result["total"]:result["total"]=None
        if not any(not row.get("usageUnknown") for row in usage_rows):
            result.update(input=None,output=None,cached=None)
    return result


def pending(db,cfg,uid,*,page=1,cursor=0):
    """Owner tasks and requests awaiting approval. Use page, then next cursor starting at page 1."""
    if uid:raise ValueError()
    data=portal.handle(db,"pending",dict(size=10,page=page,cursor=cursor))
    items=[]
    for row in data["items"]:
        if row["kind"]=="task":item=task_label(row)
        else:item=dict(id=row["id"],type=label(row["type"]),at=row["at"],target=dict(action="approval",id=row["id"]))
        items.append(dict(item,kind=row["kind"]))
    return dict(source="Paperclip pending approvals and owner tasks",page=page,items=items,
                target=dict(action="pending"),**pick(data,"missing","partial","total","more","cursor"))


def approval(db,cfg,uid):
    """Exact approval ID. Read status only. The owner decides on the original request."""
    data=portal.handle(db,"approval",dict(id=uid))
    return dict(source="Paperclip approval",**pick(data,"id","status","time","agent","itemsMissing"),
                kind=label(data["kind"]),target=dict(action="approval",id=data["id"]),
                tasks=[task_label(r) for r in data["items"][:10]],more=len(data["items"])>10)


def article(uri):
    # A publication receipt proves creation, not continued availability.
    try:
        info=viking.Client()("fs/stat",uri=uri,timeout=3)
        if info.get("uri")==uri and info.get("access")!="denied" and not info.get("isDir"):
            return dict(action="report",id=uri,source="OpenViking fs/stat",state="available")
    except UNAVAILABLE:pass
    return dict(state="availability_unknown")


def library(db,cfg,uid):
    """Knowledge setup and shared metadata only."""
    ready=bool(locker.read("knowledge-ready.json"))
    result=dict(source="OpenViking setup and workspace settings",ready=ready,sharedSearch=ready,
                workbenchRecall="workbench" in cfg.get("recall",[]),learning=cfg.get("learning",[]))
    if "autoLearning" in cfg:
        result.update(knowledge.learning_state(db,cfg,ready))
    else:
        result["legacyLearning"]=bool(cfg.get("learning") or cfg.get("recall"))
    if ready and uid:
        # A reference is not a grant. Only check shared material as the workbench.
        if not viking.path_ok(uid,knowledge.ROOTS):raise ValueError()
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
            job=pick(row,"id","state","busy","requested","zone","next","last","status","unconfirmed")
            if target.get("detached"):job["detached"]=True
            job.update(action="schedule",kind=target["kind"],edition=bool(target.get("edition")),name=label(row.get("name")))
            if row.get("latest"):
                latest=row["latest"]
                job["latestReceipt"]=dict(action="schedule",id="receipt:"+latest["id"],**pick(latest,"state","created","issue"))
            jobs.append(job)
    return jobs


def schedule(db,cfg,uid,*,page=1,cursor=""):
    """Hermes cron, Compile and receipt:<id> for a specific occurrence."""
    result=dict(source="Hermes cron, Cogniva receipts and OpenViking Compile")
    if uid.startswith("receipt:"):
        receipt=uid.partition(":")[2]
        if not receipt:raise ValueError()
        records=plans.receipt_rows(db,dict(receipt=receipt))["items"]
        if records:
            row=records[0]
            result["receipt"]=dict(id=uid,**pick(row,"job","instant","state","issue","delivery"))
            reason(result["receipt"],row.get("detail"))
        return result
    try:
        jobs=clock(db,uid,False)
        result.update(jobs=jobs[(page-1)*20:page*20],page=page,more=len(jobs)>page*20)
        if jobs and uid:
            history=plans.job_history(db,uid,cursor)
            result["runs"]=[]
            for row in history["items"][:20]:
                run=pick(row,"status","claimed_at","finished_at","scheduled_instant")
                if row.get("receipt"):run["target"]=dict(action="schedule",id="receipt:"+row["receipt"])
                result["runs"].append(run)
            if history.get("more") and result["runs"]:result["cursor"]=result["runs"][-1]["claimed_at"]
    except UNAVAILABLE:result["cronIncomplete"]=True
    if page==1 and (not uid or uid.startswith("compile:")):
        try:
            items,partial=plans.compile_jobs(include_activity=False)
            result["compile"]=[pick(row,"id","state","next","last") for row in items if not uid or uid==row["id"]]
            if partial:result["compileIncomplete"]=True
        except UNAVAILABLE:result["compileUnavailable"]=True
    return result


def reason(record,code):
    # Only published message keys. Never pass through native error text.
    if code and code in i18n.packs().get("en",{}).get("messages",{}):
        record["reason"]={lang:i18n.text(lang,code) for lang in ("zh-CN","en")}


def notice(db,token):
    if not token:return dict(state="unknown")
    row=db.execute("SELECT state,route,changed FROM forwards WHERE id=?",(token,)).fetchone()
    if not row:return dict(state="no_matching_receipt")
    data=dict(state=row["state"],channel=row["route"].partition(":")[0],updated=row["changed"],
              sameDestination=row["route"]==studio.destination(studio.config(db)))
    reason(data,"cal."+row["state"])
    return data


def briefing_item(db,client,row):
    import delivery
    item=dict(action="report",id=row["uri"],modified=row.get("modTime"))
    if not studio.destination(studio.config(db)):
        item["next"]=dict(action="channels")
        return item
    try:
        tag=knowledge.detail(db,client,"owner",row["uri"]).get("deliveryTag")
        if tag:item["currentVersionAndDestination"]=notice(db,delivery.code("briefing-"+tag))
    except UNAVAILABLE:item["currentVersionAndDestination"]=dict(state="unknown")
    return item


def briefing(db,tz,today,selected=None):
    # Compile is a separate, manually forwarded product. Do not associate an agent
    # run, automatic push or an older version's receipt with this document.
    if not locker.read("knowledge-ready.json"):return dict(ready=False)
    client=viking.Client()
    root=knowledge.shelves("owner")["briefing"]
    result=dict(source="OpenViking Compile",forwarding="manual")
    if selected:
        studio.ensure(viking.path_ok(selected,[root]) and selected.endswith(".md") and label(selected),"api.invalid")
        row=client("fs/stat",uri=selected,timeout=3)
        studio.ensure(row.get("uri")==selected and row.get("access")!="denied" and not row.get("isDir"),"api.invalid")
        return dict(result,selected=briefing_item(db,client,row))
    config=synthesis.saved(client,"briefing")
    result["configured"]=bool(config)
    if config:
        result.update(pick(config,"auto_update","next_triggered_slot"))
        try:result["runs"]=[pick(r,"status","time","end") for r in synthesis.history(client,config)[:3]]
        except UNAVAILABLE:result["runsUnavailable"]=True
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
        result["recentToday"].append(briefing_item(db,client,row))
        if len(result["recentToday"])==3:
            result["more"]=True
            break
    return result


def report(db,cfg,uid,*,page=1):
    """Daily plans, runs, publications and delivery today, or an exact edition URI. Use receipt for a failed run."""
    zone=plans.zone(db)
    tz=ZoneInfo(zone)
    now=dt.datetime.fromtimestamp(studio.now(),tz)
    today=now.date()
    selected=None
    if viking.path_ok(uid,[knowledge.shelves("owner")["briefing"]]):
        return dict(zone=zone,now=now.isoformat(),scope="selected_report_only",briefing=briefing(db,tz,today,uid))
    if uid.startswith("viking://"):
        studio.ensure(viking.path_ok(uid,[viking.LIBRARY]),"api.invalid")
        selected=uid
    result=dict(source="Hermes cron, Cogniva occurrences and forwards",zone=zone,now=now.isoformat(),page=page,
                currentNotify=cfg.get("notify") or None,
                evidence="sent = sender accepted only, receipt by recipient unknown. contact = Weixin needs a new message. "
                         "A schedule or a successful trigger alone is not a publication. Never resend or regenerate.")
    result["today"]=[]
    for i,r in enumerate(plans.editions(db,today,tz,uid,selected)):
        if i<(page-1)*12:continue
        if len(result["today"])>=12:
            result["moreRuns"]=True
            break
        run=pick(r,"id","job","instant","state","issue","legacy","editionUnconfirmed")
        run["receipt"]=dict(action="schedule",id="receipt:"+r["id"])
        reason(run,r["detail"])
        doc=r["document"]
        if doc and r["issue"] and plans.publication(db,document=doc)==r["issue"]:
            run["publication"]=article(doc)
            run["delivery"]=notice(db,r["notices"]) if r["notices"]!="" else dict(state="no_push_destination_at_run")
        elif r["notices"]:run["progressNotice"]=notice(db,r["notices"])
        publication=run.get("publication",{})
        if publication.get("id"):
            run["target"]=pick(publication,"action","id")
            if not cfg.get("notify"):run["next"]=dict(action="channels")
        elif r["issue"] and r["state"] in ("assigned","in_review","blocked"):
            run["target"]=dict(action="task",id=r["issue"])
        else:run["target"]=run["receipt"]
        if selected and r["edition_day"]!=today.isoformat():
            result["selected"]=dict(run,editionDay=r["edition_day"])
        else:result["today"].append(run)
    if selected:
        result["scope"]="selected_report_only"
        previous=result.get("selected") or next(iter(result["today"]),{})
        uid=previous.get("job")
    if not selected or uid:
        try:
            jobs=clock(db,uid,True)
            result.update(plans=jobs[(page-1)*12:page*12],morePlans=len(jobs)>page*12)
        except UNAVAILABLE:result["plansUnavailable"]=True
    if cfg.get("notify"):
        try:result["currentChannel"]=channels(db,cfg,cfg["notify"])
        except UNAVAILABLE:result["currentChannel"]=dict(state="unknown")
    if page==1 and not selected and (not uid or uid=="compile:briefing"):
        try:result["briefing"]=briefing(db,tz,today)
        except UNAVAILABLE:result["briefing"]=dict(state="unknown")
    return result


# Business queries only. The current UI supplies all discoverable pages and their names.
READERS={f.__name__:f for f in (report,team,task,schedule,channels,model,library,server,usage,pending,approval,customize)}

TOOL=dict(name="workspace_status",annotations=dict(readOnlyHint=True,destructiveHint=False),
          description="Read Cogniva status on demand. For member onboarding use team ("+
          ", ".join(["Codex","Hermes",*cloud.LABELS.values()])+"). "+ " ".join(k+": "+(f.__doc__ or "") for k,f in READERS.items())+
          " Use target first, then next if useful. Link action and id only when available in the current UI. "
          "A missing record or unavailable source cannot prove failure.",
          inputSchema=dict(type="object",required=["topic"],additionalProperties=False,properties={
              "topic":dict(type="string",enum=list(READERS)),
              "id":dict(type="string",description="Optional exact object reference from the page or a previous result."),
              "q":dict(type="string",maxLength=80,description="Task search by title or number, without id."),
              "page":dict(type="integer",minimum=1,maximum=100000,description="Next page of task, pending, team, report or schedule results."),
              "cursor":dict(type=["integer","string"],description="Returned pending window or schedule history cursor.")}))


def call(db,params):
    args=params.get("arguments",{})
    if (params.get("name")!=TOOL["name"] or not isinstance(args,dict)
            or set(args)-{"topic","id","page","q","cursor"} or not isinstance(args.get("topic"),str)
            or args["topic"] not in READERS):raise ValueError()
    uid=args.get("id","")
    if not isinstance(uid,str) or len(uid)>360 or re.search(r"[\x00-\x1f\[\]]",uid):raise ValueError()
    topic=args["topic"]
    options={k:v for k,v in args.items() if k not in ("topic","id")}
    if "page" in options:
        page=options["page"]
        if topic not in ("task","team","schedule","report","pending") or type(page)!=int or not 1<=page<=100000:
            raise ValueError()
        if topic=="task" and uid:raise ValueError()
    if "q" in options:
        q=options["q"]
        if topic!="task" or uid or not label(q) or len(q)>80 or not q.strip():raise ValueError()
    if "cursor" in options:
        cursor=options["cursor"]
        if topic=="schedule" and uid and isinstance(cursor,str) and len(cursor)<=64:
            dt.datetime.fromisoformat(cursor)
        elif topic!="pending" or type(cursor)!=int:raise ValueError()
    db.execute("PRAGMA query_only=ON")
    cfg=studio.config(db)
    if not cfg.get("active") or not cfg.get("model"):raise ValueError()
    return dict(action=topic,**READERS[topic](db,cfg,uid,**options))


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
