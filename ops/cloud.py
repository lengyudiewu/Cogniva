"""Paperclip onboarding for the owner, plus direct tasks for the owner and assistant."""
import json,os,uuid,time
from datetime import datetime

# Single owner. Never persist a pairing capability or return it to the Hermes tools.
_pending={}
def remember(agent,public,pair):
    until=datetime.fromisoformat(pair["expiresAt"].replace("Z","+00:00")).timestamp()
    item=dict(endpoint=public+"/mcp/runner",code=pair["pairingCode"],expires=pair["expiresAt"])
    _pending[agent]=(until,pair.get("bindingId"),item)
    return item

from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError
from urllib.parse import urlsplit
import desktop, public_site

ORIGIN=os.getenv("COGNIVA_PAPERCLIP_ORIGIN","").rstrip("/")
SESSION=Path("/state/pairing-session")
LABELS={"grok":"Grok Bot","dot":"Dots"}
class Problem(Exception):pass

def allowed():
    u=urlsplit(ORIGIN)
    return bool(u.scheme=="https" and u.hostname and not (u.username or u.password or u.path or u.query or u.fragment))

def operator_session(jar,company):
    if not allowed():return
    cookie="; ".join(c.name+"="+c.value for c in jar if not c.is_expired())
    if not cookie:raise Problem("api.paperclip_login")
    tmp=SESSION.with_suffix(".new")
    tmp.write_text(json.dumps(dict(cookie=cookie,company=company,origin=ORIGIN)))
    os.chmod(tmp,0o600)
    os.chown(tmp,10001,10001)
    tmp.replace(SESSION)

def management():
    if not allowed():raise Problem("api.paperclip_url")
    if not SESSION.exists():raise Problem("api.paperclip_init")
    auth=json.loads(SESSION.read_text())
    if auth["origin"]!=ORIGIN:raise Problem("api.paperclip_reset")
    prefix="companies/"+auth["company"]+"/"
    def call(path,data=None,method=None):
        base="http://paperclip:3100"
        req=Request(base+"/api/"+path,None if data is None else json.dumps(data).encode(),
            headers={"Origin":base,"Cookie":auth["cookie"],"Content-Type":"application/json"},method=method)
        try:
            with build_opener(ProxyHandler({})).open(req,timeout=18) as f:return None if f.status==204 else json.load(f)
        except HTTPError as e:
            if e.code in (401,403):raise Problem("api.paperclip_auth") from None
            if e.code==409:raise Problem("api.connection_changed") from None
            raise Problem("api.paperclip_request") from None
    return prefix,call

def activity(db):
    c=desktop.vault("paperclip-codex")
    prefix="companies/"+c["company"]+"/"
    issues=desktop.pc(c,prefix+"issues?limit=100")
    if isinstance(issues,dict):issues=issues.get("issues",[])
    direct={x[0] for x in db.execute("SELECT issue FROM jobs WHERE issue IS NOT NULL")}
    names={a["id"]:a["name"] for a in desktop.pc(c,prefix+"agents")}
    rows=[]
    for issue in issues:
        src,dst=issue.get("createdByAgentId"),issue.get("assigneeAgentId")
        if issue.get("id") in direct or not src:continue
        rows.append(dict(source=names.get(src,"Agent"),target=names.get(dst) if dst and dst!=src else None,
           title=issue["title"],status=issue["status"],number=issue.get("identifier"),parent=issue.get("parentId"),id=issue["id"]))
    return rows

def verification_pending(routine):
    from datetime import datetime,timezone
    last=routine.get("lastExchange") or {}
    if last.get("kind")!="verify" or last.get("status") not in ("prepared","sending","accepted"):return False
    return not last.get("expiresAt") or datetime.fromisoformat(last["expiresAt"])>datetime.now(timezone.utc)

def shared_bot(db):
    row=db.execute("SELECT agent FROM grok_route WHERE slot=1").fetchone()
    return row[0] if row else None

def bots(db):
    return [dict(id=a,name=n) for a,n in db.execute(
        "SELECT agent,name FROM external_members WHERE kind='grok' OR kind LIKE 'grok:%' ORDER BY rowid")]

def member(db,key,bot):
    if key=="grok" and bot:
        for b in bots(db):
            if b["id"]==bot:return b["id"],b["name"]
        raise Problem("api.grok_changed")
    return db.execute("SELECT agent,name FROM external_members WHERE kind=?",(key,)).fetchone()

def handle(db,op,data):
    if op=="pending":
        public="https://"+public_site.active() if public_site.active() else ORIGIN
        rows=[]
        for slot,agent,name in db.execute("SELECT kind,agent,name FROM external_members"):
            until,binding,item=_pending.get(agent,(0,None,{}))
            if until>time.time() and item.get("endpoint")==public+"/mcp/runner":
                rows.append(dict(kind=slot.split(":")[0],agent=agent,name=name,binding=binding))
        return {"items":rows}
    if op=="activity":return {"rows":activity(db)}
    key=data.get("provider")
    if key not in LABELS:raise Problem("api.member_type")
    if op in ("list","read","send"):return direct_tasks(db,op,data)
    if not allowed() and op=="state":return {"phase":"local"}
    previous=member(db,key,data.get("bot"))
    if not previous and op=="state":return {"phase":"new"}
    if not previous and op!="invite":raise Problem("api.member_type")
    prefix,call=management()
    url=prefix+key+"-invitations"
    def binding(agent):return prefix+"agents/"+str(uuid.UUID(agent))+"/"+key+"-binding"
    if op=="invite":
        name=str(data.get("name","")).strip()[:100] or LABELS[key]
        flags={"enableGrokBot":True,"enableNativeRunner":True} if key=="grok" else {"enableOpenAiDot":True}
        settings="instance/settings/experimental"
        current=call(settings)
        if not all(current.get(k) for k in flags):call(settings,flags,"PATCH")
        adding=key=="grok" and data.get("add")=="1"
        if adding and any(b["name"].casefold()==name.casefold() for b in bots(db)):
            raise Problem("api.grok_duplicate")
        if previous and not adding:
            old=call(binding(previous[0]))
            if (old.get("binding") or {}).get("connected"):
                return handle(db,"state",data)
        invitation=call(url) or {}
        if not invitation.get("agent"):invitation=call(url,dict(name=name,botName=name) if key=="grok" else {})
        agent=invitation["agent"]
        slot=key
        if key=="grok":
            selected=agent.get("botName") or agent["name"]
            if (adding and selected!=name) or (previous and not adding and previous[0]!=agent["id"]):
                raise Problem("api.grok_pending")
            existing=db.execute("SELECT kind FROM external_members WHERE agent=?",(agent["id"],)).fetchone()
            if existing:slot=existing[0]
            elif previous:slot="grok:"+agent["id"]
        else:selected=agent["name"]
        previous=(agent["id"],selected)
        db.execute("INSERT OR REPLACE INTO external_members VALUES(?,?,?)",(slot,*previous))
        if key=="grok" and data.get("route")=="shared":
            db.execute("INSERT OR REPLACE INTO grok_route VALUES(1,?)",(previous[0],))
        db.commit()
        if invitation.get("approvalId"):return {"phase":"approval","agent":agent["id"]}
    if not previous:return {"phase":"new"}
    path=binding(previous[0])
    info=call(path)
    b=info.get("binding") or {}
    if not info.get("enabled"):return {"phase":"disabled"}
    domain=public_site.active()
    public="https://"+domain if domain else ORIGIN
    if info.get("resourceUrl")!=public+"/mcp/runner":raise Problem("api.paperclip_host")
    until,bid,item=_pending.get(previous[0],(0,None,{}))
    reusable=(until>time.time() and item.get("endpoint")==public+"/mcp/runner"
              and b.get("status")=="pairing" and (not bid or bid==b.get("id")))
    if not reusable:_pending.pop(previous[0],None)
    if op=="disconnect":
        if data.get("bot")!=previous[0] or not b.get("id") or b["id"]!=data.get("binding"):raise Problem("api.connection_changed")
        if b.get("assignment") or info.get("queuedTaskCount"):raise Problem("api.wait_task")
        call(path,None,"DELETE")
        _pending.pop(previous[0],None)
        if (call(path).get("binding") or {}).get("connected"):raise Problem("api.connection_changed")
        return {"ok":True}
    if op=="guide" and reusable:
        return dict(phase="pairing",agent=previous[0],name=previous[1],binding=b.get("id"),**item)
    if op=="invite" and (not b or b.get("status")=="pairing"):
        if not info.get("canConfigureConnection"):return {"phase":"approval"}
        pair=call(path,{"replaceBindingId":b["id"]} if b else {})
        return dict(phase="pairing",name=previous[1],agent=previous[0],binding=pair.get("bindingId"),**remember(previous[0],public,pair))
    if op=="event-test" and key=="dot":
        if not (b.get("connected") and b.get("subscriptionVerified")):raise Problem("api.dot_offline")
        if not b.get("hasPendingChallenge") and not b.get("wakeVerified"):
            call(path+"/event-test",dict(bindingId=b["id"]))
        return handle(db,"state",data)
    if key=="grok" and op in ("routine","verify"):
        if not b.get("connected"):raise Problem("api.grok")
        routine=b.get("routine") or {}
        if info.get("recoveryNeeded") or routine.get("recoveryNeeded"):raise Problem("api.grok_recovery")
        if data.get("binding") and data["binding"]!=b["id"]:raise Problem("api.connection_changed")
        if op=="routine":
            if not data.get("url") or not data.get("key"):raise Problem("api.invalid")
            revision=routine.get("revision",0)
            if str(revision)!=data.get("revision","0"):raise Problem("api.connection_changed")
            call(path+"/routine",dict(botName=previous[1],bindingId=b["id"],expectedRevision=revision,
                 webhookUrl=data["url"],webhookKey=data["key"]),"PUT")
        else:
            if not routine.get("configured"):raise Problem("api.grok_setup")
            if not b.get("wakeVerified") and not verification_pending(routine):
                call(path+"/verify",dict(bindingId=b["id"],requestId=str(uuid.uuid4())))
        return handle(db,"state",data)
    phase="new"
    if b:
        phase="pairing"
        if b.get("connected"):phase="subscribe" if key=="dot" else "routine"
        if key=="dot" and b.get("subscriptionExpired"):phase="expired"
        if key=="dot" and b.get("hasPendingChallenge"):phase="checking"
        if b.get("connected") and b.get("wakeVerified") and b["status"]=="ready" and info.get("agentLifecycleState")=="ready":phase="ready"
    elif not info.get("canConfigureConnection"):phase="approval"
    result={"phase":phase,"agent":previous[0],"binding":b.get("id"),"hasGuide":reusable,"name":previous[1],"busy":bool(b.get("assignment")),"subscribed":bool(b.get("subscriptionVerified"))}
    if key=="grok":
        routine=b.get("routine") or {}
        result.update(agent=previous[0],shared=previous[0]==shared_bot(db),bots=bots(db),binding=b.get("id"),revision=routine.get("revision",0),
                      queued=info.get("queuedTaskCount",0))
        if info.get("recoveryNeeded") or routine.get("recoveryNeeded"):result["phase"]="recovery"
        elif phase=="routine" and routine.get("configured"):
            last=routine.get("lastExchange") or {}
            if verification_pending(routine):result["phase"]="checking"
            elif last.get("kind")=="verify" and last.get("status")=="rejected":result["phase"]="rejected"
            else:result["phase"]="verify"
    return result



def direct_tasks(db,op,data):
    """A direct chat is an owner-assigned Paperclip issue. No transcript replica."""
    key=data["provider"]
    row=member(db,key,data.get("bot"))
    offline="api.grok_offline" if key=="grok" else "api.dot_offline"
    if not row:raise Problem(offline)
    agent=str(uuid.UUID(row[0]))
    prefix,call=management()
    def direct(issue):
        return (issue.get("companyId")==prefix.split("/")[1] and issue.get("assigneeAgentId")==agent
                and issue.get("createdByUserId") and not issue.get("createdByAgentId")
                and not issue.get("hiddenAt") and not issue.get("deletedAt"))
    def brief(i):
        return dict(id=i["id"],number=i.get("identifier"),title=i["title"],status=i["status"],updated=i.get("updatedAt"))
    if op=="list":
        try:offset=int(data.get("offset") or 0)
        except (ValueError,TypeError):raise Problem("api.invalid") from None
        if offset<0:raise Problem("api.invalid")
        rows=call(prefix+f"issues?assigneeAgentId={agent}&limit=50&offset={offset}")
        if isinstance(rows,dict):rows=rows["issues"]
        return dict(items=[brief(i) for i in rows if direct(i)],more=len(rows)==50)
    issue_id=data.get("id","")
    if issue_id:
        try:path="issues/"+str(uuid.UUID(issue_id))
        except (ValueError,AttributeError):raise Problem("api.invalid") from None
        issue=call(path)
        if issue["id"]!=issue_id or not direct(issue):raise Problem("api.grok_changed" if key=="grok" else "api.dot_changed")
    if op=="read":
        if not issue_id:raise Problem("api.invalid")
        if data.get("terminal_only") is True and issue["status"] not in ("done","blocked","cancelled","in_review"):
            return brief(issue)
        messages=[dict(mine=True,text=issue.get("description") or issue["title"])]
        latest_request=issue.get("createdAt","")
        for c in call(path+"/comments?order=asc"):
            if c.get("deletedAt") or not c.get("body"):continue
            mine=not c.get("authorAgentId") and c.get("authorUserId")==issue["createdByUserId"]
            if mine:latest_request=c.get("createdAt","")
            if mine or c.get("authorAgentId")==agent:
                messages.append(dict(mine=mine,text=c["body"],id=c["id"]))
        if messages[-1]["mine"] and issue["status"] in ("done","blocked","in_review"):
            # Some native runners finish with a structured result and no comment.
            runs=call(path+"/runs?view=recent")
            run=next((r for r in runs if r.get("agentId")==agent and r.get("status")=="succeeded"
                      and (r.get("finishedAt") or "")>=latest_request),None)
            if run:
                detail=call("heartbeat-runs/"+str(uuid.UUID(run["id"])))
                result=(detail.get("resultJson") or {}).get("result") or {}
                if (detail.get("agentId")==agent and detail.get("companyId")==issue["companyId"]
                    and detail.get("nativeIssueId")==issue_id and isinstance(result,dict)
                    and isinstance(result.get("summary"),str) and result["summary"].strip()):
                    messages.append(dict(mine=False,text=result["summary"],id=run["id"]))
        return dict(**brief(issue),messages=messages)
    text=data.get("prompt","").strip()
    if op!="send" or not text or len(text)>16000:raise Problem("api.invalid")
    if handle(db,"state",{"provider":key,"bot":agent})["phase"]!="ready":raise Problem(offline)
    if issue_id:
        result=call(path+"/comments",dict(body=text,reopen=issue["status"] in ("done","cancelled")))
        return dict(id=issue_id,number=issue.get("identifier"),comment=result.get("id"))
    issue=call(prefix+"issues",dict(title=text.splitlines()[0][:96],description=text,
                                    status="todo",assigneeAgentId=agent))
    if not direct(issue):raise Problem("api.grok_changed" if key=="grok" else "api.dot_changed")
    return dict(id=issue["id"],number=issue.get("identifier"),duplicate=bool(issue.get("deduplicated")))

def for_assistant(db,action,args):
    """Direct work only. Pairing and routine secrets stay on the owner UI."""
    name,_,op=action.partition("_")
    key={"dots":"dot","grok":"grok"}.get(name)
    if not key or op not in ("list","send","read"):raise Problem("api.invalid")
    data={**args,"provider":key}
    if key=="grok" and not data.get("bot"):
        members=bots(db)
        if len(members)>1:
            if op=="list":return {"bots":members,"phase":"select"}
            route=shared_bot(db)
            if op!="send" or data.get("id") or not any(m["id"]==route for m in members):
                raise Problem("api.grok_select")
            data["bot"]=route
        elif members:data["bot"]=members[0]["id"]
    if op=="list":
        info=handle(db,"state",data)
        if info["phase"] in ("new","local","disabled","approval","pairing"):return info
        return {**info,**direct_tasks(db,"list",data)}
    if op=="read":return direct_tasks(db,"read",data)
    import studio
    if not allowed():raise Problem("api.paperclip_url")
    target=studio.config(db).get("notify")
    sent=direct_tasks(db,"send",data)
    notify=bool(target and not sent.get("duplicate"))
    if notify:
        db.execute("INSERT OR REPLACE INTO dot_delivery(issue,after_id,target,bot) VALUES(?,?,?,?)",
                   (sent["id"],sent.get("comment") or "",target,data.get("bot") if key=="grok" else ""))
    return {**sent,"notify":notify}

def delivery_schema(db):
    db.execute("CREATE TABLE IF NOT EXISTS grok_route(slot INTEGER PRIMARY KEY,agent TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS dot_delivery(issue TEXT PRIMARY KEY, after_id TEXT, target TEXT, bot TEXT DEFAULT '')")
    if not any(row[1]=="bot" for row in db.execute("PRAGMA table_info(dot_delivery)")):
        db.execute("ALTER TABLE dot_delivery ADD COLUMN bot TEXT DEFAULT ''")

def deliver_ready(db):
    import studio
    for uid,after,target,bot in db.execute("SELECT issue,after_id,target,bot FROM dot_delivery").fetchall():
        try:
            item=direct_tasks(db,"read",{"id":uid,"terminal_only":True,"provider":"grok" if bot else "dot","bot":bot})
            if item["status"] not in ("done","blocked","cancelled","in_review"):continue
            messages=item["messages"]
            start=next((i for i,m in enumerate(messages) if m.get("id")==after),None) if after else 0
            if start is None:continue
            replies=[m["text"] for m in messages[start+1:] if not m["mine"]]
            if not replies and item["status"]!="cancelled":continue
            cfg=studio.config(db)
            if cfg.get("notify")!=target or studio.report(cfg).get("live",{}).get(target)!="connected":continue
            claimed=db.execute("DELETE FROM dot_delivery WHERE issue=? AND after_id=? AND target=?",
                               (uid,after,target)).rowcount
            db.commit()
            if claimed and replies:
                studio.handle(db,{},"deliver",{"text":replies[-1],"_internal_codex":True})
        except (OSError,Problem,ValueError,KeyError,studio.Issue):
            continue

def watch_results(connect):
    import threading,time
    with connect() as db:
        delivery_schema(db)
    def watch():
        while True:
            time.sleep(15)
            try:
                with connect() as db:deliver_ready(db)
            except Exception:
                print("Paperclip notification check unavailable",flush=True)
    threading.Thread(target=watch,name="member-results",daemon=True).start()


