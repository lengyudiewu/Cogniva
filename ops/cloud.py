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
from locker import read

ORIGIN=os.getenv("COGNIVA_PAPERCLIP_ORIGIN","").rstrip("/")
SESSION=Path("/state/pairing-session")
LABELS={"grok":"Grok Bot","dot":"Dots"}
class Problem(Exception):pass

def public_origin():
    return public_site.origin() if public_site.ENABLED else ORIGIN

def https_origin(origin):
    u=urlsplit(origin)
    return bool(u.scheme=="https" and u.hostname and not (u.username or u.password or u.path or u.query or u.fragment))

def allowed():
    return https_origin(public_origin())

def operator_session(jar,company):
    # Private bootstrap and the Hermes lifecycle use the stable installation
    # identity even when the owner temporarily selects HTTP.
    if not https_origin(ORIGIN):return
    cookie="; ".join(c.name+"="+c.value for c in jar if not c.is_expired())
    if not cookie:raise Problem("api.paperclip_login")
    tmp=SESSION.with_suffix(".new")
    tmp.write_text(json.dumps(dict(cookie=cookie,company=company,origin=ORIGIN)))
    os.chmod(tmp,0o600)
    os.chown(tmp,10001,10001)
    tmp.replace(SESSION)

def management(*,internal=False):
    if not internal and not allowed():raise Problem("api.paperclip_url")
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
    # Keep the previous member API compatible with existing local clients.
    import portal
    return portal.activity(db,desktop.vault("paperclip-codex"),{"size":"100"})["items"]

def grok_attempt(routine):
    # A public snapshot marker, never a credential or a native correlation ID.
    source=f"paperclip:grok:retry:{routine['bindingId']}:{routine['revision']}:{routine['lastExchange']['id']}"
    return uuid.uuid5(uuid.NAMESPACE_URL,source).hex

def grok_phase(info,b,agent,company):
    """Use the current native routine revision. HTTP receipt alone never admits work."""
    from datetime import timezone
    r=b.get("routine")
    if info.get("recoveryNeeded") or (isinstance(r,dict) and r.get("recoveryNeeded")):
        return "recovery",None
    if (b.get("connected") is not True or not b.get("id") or b.get("providerKind")!="grok_bot"
        or b.get("agentId")!=agent or b.get("companyId")!=company):
        return "error",None
    if r is None and b.get("status")=="connected" and b.get("wakeVerified") is False:
        return "routine",None
    if (not isinstance(r,dict) or r.get("configured") is not True or r.get("bindingId")!=b["id"]
        or type(r.get("revision")) is not int or r["revision"]<1):
        return "error",None
    last=r.get("lastExchange")
    if last is not None and (not isinstance(last,dict) or last.get("kind") not in
        ("verify","mailbox_updated","authority_revoked")):return "error",None
    verified=b.get("wakeVerified") is True and r.get("verified") is True and b.get("status")=="ready"
    if not verified and (b.get("wakeVerified") is not False or r.get("verified") is not False
                         or b.get("status")!="connected"):
        return "error",None
    # Native recovery cancels outstanding deliveries and clears verification.
    # It preserves historical settled receipts, including earlier ACKs.
    if (not verified and last and last.get("id") and info.get("recoveryNeeded") is False
        and r.get("recoveryNeeded") is False and r.get("verifiedAt") is None
        and (last.get("status") in ("cancelled","acknowledged")
             or last.get("kind")!="verify" and last.get("status")=="rejected")):
        return "verify",None
    wake=None
    if last and last.get("kind")=="verify":
        status=last.get("status")
        if (status=="rejected" and not verified and isinstance(last.get("id"),str) and last["id"]
            and info.get("recoveryNeeded") is False and r.get("recoveryNeeded") is False):
            return "rejected",None
        if status=="unknown":return "recovery",None
        try:
            end=datetime.fromisoformat(last["expiresAt"])
            now=datetime.now(timezone.utc)
            if verified:
                # A valid ACK remains valid after the deadline for receiving it.
                ack=datetime.fromisoformat(last["acknowledgedAt"])
                if status!="acknowledged" or ack>=end or ack>now:return "error",None
                wake="acknowledged"
            elif end<=now:return "recovery",None
            elif status in ("prepared","sending"):return "checking","sending"
            elif status=="accepted" and last.get("httpStatus")==200:return "checking","delivered"
            else:return "error",None
        except (KeyError,TypeError,ValueError):return "error",None
    elif not verified:
        return ("verify",None) if last is None else ("error",None)
    # Later work notifications may replace the latest verification exchange.
    if info.get("agentLifecycleState")=="ready":return "ready",wake
    if info.get("agentLifecycleState")=="verifying":return "checking",wake
    return "error",None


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

def bind_tools(call,prefix,key,agent,remove=False,*,renew=False):
    team=read("team.json",{})
    profile=team.get("profiles",{}).get(key)
    if not profile:
        if renew or (team and not remove):raise Problem("api.connection_changed")
        return
    path=prefix+"tools/profiles/"+str(uuid.UUID(profile))
    target=dict(targetType="agent",targetId=agent)
    if remove:return call(path+"/unbind",target)
    # Only Grok still binds at invitation. Lost replies and legacy Dot members never acquire new grants here.
    # Read the native grant first. Never restore a revoked grant on renewal.
    company=prefix.split("/")[1]
    result=call(prefix+"tools/profiles")
    rows=result.get("profiles") if isinstance(result,dict) else None
    if not isinstance(rows,list):raise Problem("api.connection_changed")
    found=matches=0
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get("bindings"),list):
            raise Problem("api.connection_changed")
        if row.get("id")==profile:
            if row.get("companyId")!=company or row.get("status")!="active" or row.get("defaultAction")!="deny":
                raise Problem("api.connection_changed")
            found+=1
        for link in row["bindings"]:
            if not isinstance(link,dict) or not link.get("targetType"):raise Problem("api.connection_changed")
            if link["targetType"]!="agent":continue
            if not link.get("targetId"):raise Problem("api.connection_changed")
            if link["targetId"]!=agent:continue
            if row.get("id")!=profile or link.get("companyId")!=company or link.get("profileId")!=profile:
                raise Problem("api.connection_changed")
            matches+=1
    if found!=1 or matches>1 or (renew and not matches):raise Problem("api.connection_changed")
    if key=="dot":return not matches
    if not matches:call(path+"/bind",target)

# One local Dot slot. A new native installation creates the managed profile
# binding too. Don't pre-grant, rebind, or backfill legacy members.
def dot_record(db,agent,binding,proof,state):
    db.execute("CREATE TABLE IF NOT EXISTS dot_first(slot INTEGER PRIMARY KEY CHECK(slot=1),agent TEXT,binding TEXT,proof TEXT,state TEXT,installation TEXT)")
    db.execute("INSERT INTO dot_first VALUES(1,?,?,?,?,NULL)",(agent,binding,proof,state))

def dot_receipt(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dot_first'").fetchone():
        return db.execute("SELECT agent,binding,proof,state,installation FROM dot_first").fetchone()

def require_dot(ok):
    if not ok:raise Problem("api.connection_changed")

def dot_empty(call,prefix,agent):
    import hashlib,team
    company=prefix.split("/")[1]
    pid=read("team.json",{})["profiles"]["dot"]
    profiles=call(prefix+"tools/profiles")["profiles"]
    rows=[p for p in profiles if p["id"]==pid]
    require_dot(len(rows)==1)
    profile=rows[0]
    cid=str(uuid.UUID(profile["metadata"]["connectionId"]))
    require_dot(profile["companyId"]==company and profile["profileKey"]=="app:"+cid
        and profile["metadata"]==dict(source="app_gallery_finish",connectionId=cid)
        and profile["name"]=="Cogniva dot" and profile["status"]=="active" and profile["defaultAction"]=="deny")
    require_dot(len(profile["bindings"])==1)
    gw=profile["bindings"][0]
    require_dot(gw["companyId"]==company and gw["profileId"]==pid and gw["targetType"]=="gateway"
        and gw["priority"]==10 and gw["metadata"]=={"source":"named_mcp_gateway"})
    require_dot(not any(b["targetType"]=="company" or b["targetType"]=="agent" and b["targetId"]==agent
        for p in profiles for b in p["bindings"]))
    base="tool-connections/"+cid
    c=call(base)
    require_dot(c["id"]==cid and c["companyId"]==company and c["enabled"] is True and c["status"]=="active"
        and c["name"]=="Cogniva dot" and c["transport"]=="mcp_remote" and c["connectionPurpose"]=="tool"
        and c["authKind"]=="api_key" and c["config"]==c["transportConfig"]
        and c["config"]["url"]=="http://web:8080/internal/team/dot" and c["installs"]==[])
    require_dot(profile["newToolsPendingCount"]==0 and c["healthStatus"]=="ok"
        and c["ownership"]=="customer" and c["connectionKind"]=="managed"
        and c["credentialSource"]=="paperclip_vault" and c["credentialPolicy"]=="shared"
        and not any(c.get(k) for k in ("externalCredential","hasSavedOAuthClientSecret","agentInstructions","lastError","createdByAgentId"))
        and c["config"]==dict(url="http://web:8080/internal/team/dot",mcpProtocolVersion="2025-11-25",
            agentAccessConfigured=True,mcpAgentAccessConfigured=True))
    gates=[g for g in call(prefix+"tools/gateways")["gateways"] if g["id"]==gw["targetId"]]
    require_dot(len(gates)==1 and gates[0]["profileId"]==pid and gates[0]["companyId"]==company
        and gates[0]["name"]=="Cogniva dot" and gates[0]["status"]=="active")
    require_dot(len(c["credentialRefs"])==1)
    sid=str(uuid.UUID(c["credentialRefs"][0]["secretId"]))
    require_dot(c["credentialRefs"]==[dict(name="team",key="Authorization",placement="header",prefix="Bearer ",secretId=sid)]
        and c["credentialSecretRefs"]==[dict(configPath="team",required=True,secretId=sid)])
    auth=call(base+"/grants")
    require_dot(len(auth["grants"])==1 and auth["capabilities"]["canConfigure"] is True
        and auth["capabilities"]["canViewOtherPersonalIdentities"] is True and auth["currentUserId"]
        and [m["userId"] for m in auth["members"]]==[auth["currentUserId"]]==[c["createdByUserId"]])
    grant=auth["grants"][0]
    require_dot(grant["companyId"]==company and grant["connectionId"]==cid and grant["kind"]=="organization"
        and grant["status"]=="active" and grant["isDefault"] is True and grant["credentialSecretRefs"]==c["credentialSecretRefs"]
        and not any(grant.get(k) for k in ("externalCredential","providerTenant","subjectUserId","subjectAgentId","members","delegations","revokedAt")))
    cat=call(base+"/catalog")["catalog"]
    expected={t["name"]:t for t in team.catalog("dot")}
    require_dot(len(cat)==len(expected)==len(profile["entries"])==14 and {e["name"] for e in cat}==set(expected))
    for e in cat:
        spec=expected[e["name"]]
        ro=spec["annotations"]["readOnlyHint"]
        require_dot(e["toolName"]==e["name"] and e["outputSchema"] is None
            and all(e[k]==spec[k] for k in ("description","inputSchema","annotations"))
            and e["isReadOnly"] is ro and e["isWrite"] is (not ro) and e["isDestructive"] is False
            and e["riskLevel"]==("read" if ro else "write"))
    ids={e["id"] for e in cat if e["connectionId"]==cid and e["companyId"]==company
        and e["applicationId"]==c["applicationId"] and e["status"]=="active" and e["entryKind"]=="tool"
        and e["quarantinedAt"] is None}

    require_dot(len(ids)==len(cat) and ids=={e["catalogEntryId"] for e in profile["entries"]
        if e["selectorType"]=="catalog_entry" and e["effect"]=="include" and e["conditions"] is None
        and not e.get("toolName") and not e.get("riskLevel") and e["profileId"]==pid and e["connectionId"]==cid and e["companyId"]==company and e["applicationId"]==c["applicationId"]})
    require_dot(call(base+"/installs")==dict(connectionId=cid,installs=[]))
    snapshot=[c["config"],c["credentialRefs"],c["credentialSecretRefs"],sorted(e["id"] for e in profile["entries"]),gw["id"]]
    return json.dumps(dict(company=company,connection=cid,profile=pid,gateway=gw["targetId"],grant=grant["id"],agentBindings=[],installs=[],
        allowed={e["name"]:e["id"] for e in cat},digest=hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()),sort_keys=True)

def dot_owned(rows,cid,company,agent):
    require_dot(len(rows)==1 and rows[0]["connectionId"]==cid and rows[0]["companyId"]==company
        and rows[0]["targetType"]=="agent" and rows[0]["targetId"]==agent and rows[0]["id"])
    return rows[0]["id"]

def dot_install(db,call,prefix,path,receipt,data):
    require_dot(receipt and receipt[3]=="offered")
    agent,binding,proof,_,_=receipt
    require_dot(binding and data.get("binding")==binding and data.get("bot")==agent)
    require_dot(dot_empty(call,prefix,agent)==proof)
    cid=json.loads(proof)["connection"]
    company=prefix.split("/")[1]
    base="tool-connections/"+cid+"/installs"
    info=call(path)
    b=info.get("binding") or {}
    require_dot(info.get("enabled") is True and info.get("agentLifecycleState")=="ready" and b.get("id")==binding
        and b["agentId"]==agent and b["companyId"]==company and b["providerKind"]=="openai_dot"
        and b["connected"] is True and b["status"]=="ready" and b["wakeVerified"] is True
        and b["subscriptionVerified"] is True and b["subscriptionExpired"] is False and not b.get("assignment"))
    # No native CAS. Consume once, before dispatch. An unknown outcome needs
    # operator review in Paperclip, never replay it on refresh or retry.
    require_dot(db.execute("UPDATE dot_first SET state='sent' WHERE state='offered' AND binding=?",(binding,)).rowcount==1)
    db.commit()
    result=call(base,dict(installs=[dict(targetType="agent",targetId=agent)]),"PUT")
    installed=dot_owned(result["installs"],cid,company,agent)
    db.execute("UPDATE dot_first SET state='installed',installation=?",(installed,))
    db.commit()
    require_dot(dot_owned(call(base)["installs"],cid,company,agent)==installed)

def dot_revoke(db,call,receipt):
    agent,binding,raw,state,installed=receipt
    proof=json.loads(raw)
    cid=proof["connection"]
    base="tool-connections/"+cid+"/installs"
    rows=call(base)["installs"]
    if rows:
        # An unknown PUT or a later replacement is not ours to delete.
        require_dot(installed and dot_owned(rows,cid,proof["company"],agent)==installed)
        require_dot(call(base,dict(installs=[]),"PUT")["installs"]==[] and call(base)["installs"]==[])
    db.execute("UPDATE dot_first SET state='revoked'")
    db.commit()

import threading
_dot_change=threading.Lock()
_grok_change=threading.Lock()

def handle(db,op,data):
    if data.get("provider")=="grok" and op in ("routine","verify","invite","disconnect"):
        # Never queue an old click behind a credential replacement or failed test.
        if not _grok_change.acquire(blocking=False):raise Problem("api.connection_changed")
        try:return _handle(db,op,data)
        finally:_grok_change.release()
    if data.get("provider")=="dot" and op in ("invite","disconnect","install-dot","event-test"):
        with _dot_change:return _handle(db,op,data)
    return _handle(db,op,data)

def _handle(db,op,data):
    if op=="activity":return {"rows":activity(db)}
    if not allowed():
        if op=="pending":return {"items":[]}
        if op=="state":return {"phase":"local"}
        raise Problem("api.paperclip_url")
    if op=="pending":
        public=public_origin()
        rows=[]
        for slot,agent,name in db.execute("SELECT kind,agent,name FROM external_members"):
            until,binding,item=_pending.get(agent,(0,None,{}))
            if until>time.time() and item.get("endpoint")==public+"/mcp/runner":
                rows.append(dict(kind=slot.split(":")[0],agent=agent,name=name,binding=binding))
        return {"items":rows}
    key=data.get("provider")
    if key not in LABELS:raise Problem("api.member_type")
    if op in ("list","read","send"):return direct_tasks(db,op,data)
    previous=member(db,key,data.get("bot"))
    if key=="dot" and data.get("bot") and (not previous or data["bot"]!=previous[0]):
        raise Problem("api.connection_changed")
    if not previous and op=="state":return {"phase":"new"}
    if not previous and op!="invite":raise Problem("api.member_type")
    receipt=dot_receipt(db) if key=="dot" else None
    if receipt:require_dot(previous and receipt[0]==previous[0])
    # Legacy invitations with no grant can rotate only their own unbound
    # pairing. They never acquire the explicit first-install offer.
    unbound=receipt if receipt and receipt[3]=="unbound" else None
    if unbound:receipt=None
    if receipt and receipt[3]=="revoking" and op=="invite":raise Problem("api.connection_changed")
    first=False
    prefix,call=management()
    url=prefix+key+"-invitations"
    def binding(agent):return prefix+"agents/"+str(uuid.UUID(agent))+"/"+key+"-binding"
    if op=="invite":
        name=str(data.get("name","")).strip()[:100] or LABELS[key]
        flags={"enableGrokBot":True,"enableNativeRunner":True} if key=="grok" else {"enableOpenAiDot":True}
        settings="instance/settings/experimental"
        adding=key=="grok" and data.get("add")=="1"
        if adding and any(b["name"].casefold()==name.casefold() for b in bots(db)):
            raise Problem("api.grok_duplicate")
        old=None
        if previous and not adding:
            prior=call(binding(previous[0]))
            if "binding" not in prior:raise Problem("api.connection_changed")
            old=prior["binding"]
        if data.get("binding") and (not isinstance(old,dict) or data["binding"]!=old.get("id")):
            raise Problem("api.connection_changed")
        # The UI observed no binding. A concurrent invitation must be resumed,
        # never rotated by an earlier click or a lost response.
        if old and (old.get("connected") or data.get("binding")=="" and old.get("status")=="pairing"):
            return handle(db,"state",data)
        current=call(settings)
        if not all(current.get(k) for k in flags):call(settings,flags,"PATCH")
        invitation=call(url)
        first=key=="dot" and not previous and invitation is None and bool(read("team.json",{}).get("profiles",{}).get("dot"))
        invitation=invitation or {}
        # An existing identity is a continuation, even before its first binding.
        # Reject a missing native invitation before a create could orphan another bot.
        if previous and not adding and not invitation.get("agent"):raise Problem("api.connection_changed")
        if not invitation.get("agent"):invitation=call(url,dict(name=name,botName=name) if key=="grok" else {})
        agent=invitation["agent"]
        if old is None and invitation.get("binding") is not None:raise Problem("api.connection_changed")
        slot=key
        if key=="grok":
            selected=agent.get("botName") or agent["name"]
            if (adding and selected!=name) or (previous and not adding and previous[0]!=agent["id"]):
                raise Problem("api.grok_pending")
            existing=db.execute("SELECT kind FROM external_members WHERE agent=?",(agent["id"],)).fetchone()
            if existing and existing[0].split(":")[0]!=key:raise Problem("api.connection_changed")
            if existing:slot=existing[0]
            elif previous:slot="grok:"+agent["id"]
        else:
            if previous and previous[0]!=agent["id"]:raise Problem("api.connection_changed")
            selected=agent["name"]
        if old is None:
            previous=(agent["id"],selected)
            # Keep the invitation identity for a retry, never replace an occupied slot.
            db.execute("INSERT OR IGNORE INTO external_members VALUES(?,?,?)",(slot,*previous))
            if db.execute("SELECT agent FROM external_members WHERE kind=?",(slot,)).fetchone()[0]!=previous[0]:
                raise Problem("api.connection_changed")
            if first:
                dot_record(db,agent["id"],None,None,"initial")
                receipt=dot_receipt(db)
            db.commit()
        # Record the new identity before reading the tool configuration. Pin
        # the first verified empty snapshot before approval or code issuance.
        if receipt and receipt[3]=="initial" and receipt[2] is None:
            require_dot(old is None and invitation.get("binding") is None)
            proof=dot_empty(call,prefix,agent["id"])
            db.execute("UPDATE dot_first SET proof=? WHERE state='initial' AND proof IS NULL",(proof,))
            db.commit()
            receipt=dot_receipt(db)
        if invitation.get("approvalId"):return {"phase":"approval","agent":agent["id"]}
    if not previous:return {"phase":"new"}
    path=binding(previous[0])
    info=call(path)
    b=info.get("binding") or {}
    if not info.get("enabled"):return {"phase":"disabled"}
    public=public_origin()
    if info.get("resourceUrl")!=public+"/mcp/runner":raise Problem("api.paperclip_host")
    if op=="invite" and "binding" not in info:raise Problem("api.connection_changed")
    if op=="invite" and (old is not None or info["binding"] is not None):
        # All three observations must identify the same unconnected invitation.
        provider="grok_bot" if key=="grok" else "openai_dot"
        for seen in (old,invitation.get("binding"),b):
            if (not seen or not b.get("id") or seen.get("id")!=b["id"] or seen.get("status")!="pairing"
                or seen.get("connected") is not False or seen.get("agentId")!=previous[0]
                or seen.get("companyId")!=prefix.split("/")[1] or seen.get("providerKind")!=provider):
                raise Problem("api.connection_changed")
    until,bid,item=_pending.get(previous[0],(0,None,{}))
    reusable=(until>time.time() and item.get("endpoint")==public+"/mcp/runner"
              and b.get("status")=="pairing" and (not bid or bid==b.get("id")))
    if not reusable:_pending.pop(previous[0],None)
    if receipt and receipt[3]=="revoking" and "binding" in info and info["binding"] is None:
        if op=="state":return dict(phase="error",agent=receipt[0],binding=receipt[1],name=previous[1])
        if op=="disconnect":
            require_dot(data.get("bot")==receipt[0] and data.get("binding")==receipt[1])
            dot_revoke(db,call,receipt)
            return {"ok":True}
    if op=="disconnect":
        if data.get("bot")!=previous[0] or not b.get("id") or b["id"]!=data.get("binding"):raise Problem("api.connection_changed")
        if b.get("assignment") or info.get("queuedTaskCount"):raise Problem("api.wait_task")
        cleanup=receipt and receipt[3] in ("installed","sent","revoking")
        if cleanup:
            require_dot(receipt[1]==b["id"] and b["agentId"]==receipt[0] and b["companyId"]==prefix.split("/")[1])
        if receipt:
            db.execute("UPDATE dot_first SET state=?",("revoking" if cleanup else "revoked",))
            db.commit()
        call(path,None,"DELETE")
        if cleanup:dot_revoke(db,call,receipt)
        if not receipt and not unbound:bind_tools(call,prefix,key,previous[0],True)
        _pending.pop(previous[0],None)
        if (call(path).get("binding") or {}).get("connected"):raise Problem("api.connection_changed")
        return {"ok":True}
    if op=="guide" and reusable:
        return dict(phase="pairing",agent=previous[0],name=previous[1],binding=b.get("id"),**item)
    if op=="invite" and (not b or b.get("status")=="pairing"):
        if not info.get("canConfigureConnection"):return {"phase":"approval"}
        if receipt:
            proof=dot_empty(call,prefix,previous[0])
            # Only an unconsumed offer on the exact pending original may follow
            # a rotation. Never infer consent from an unbound or revoked member.
            offer=proof==receipt[2] and (
                (receipt[3]=="initial" and receipt[1] is None and info["binding"] is None and old is None)
                or (receipt[3]=="offered" and b.get("id")==receipt[1] and b.get("status")=="pairing"))
        else:
            if unbound and b:require_dot(b["id"]==unbound[1])
            empty=bind_tools(call,prefix,key,previous[0],renew=bool(b) and not unbound)
            if unbound:require_dot(empty)
        pair=call(path,{"replaceBindingId":b["id"]} if b else {})
        item=remember(previous[0],public,pair)
        if receipt:
            if offer:
                db.execute("UPDATE dot_first SET state='offered',binding=?,proof=?",(pair["bindingId"],proof))
            else:db.execute("UPDATE dot_first SET state='closed'")
            db.commit()
        elif key=="dot" and empty:
            if unbound:db.execute("UPDATE dot_first SET binding=? WHERE state='unbound'",(pair["bindingId"],))
            else:dot_record(db,previous[0],pair["bindingId"],None,"unbound")
            db.commit()
        if not b and key=="grok" and data.get("route")=="shared":
            db.execute("INSERT OR REPLACE INTO grok_route VALUES(1,?)",(previous[0],))
            db.commit()
        return dict(phase="pairing",name=previous[1],agent=previous[0],binding=pair.get("bindingId"),**item)
    if op=="install-dot":
        require_dot(key=="dot" and receipt and receipt[1]==b.get("id"))
        dot_install(db,call,prefix,path,receipt,data)
        return handle(db,"state",data)
    if op=="event-test" and key=="dot":
        if not b.get("id") or data.get("bot")!=previous[0] or data.get("binding")!=b["id"]:
            raise Problem("api.connection_changed")
        if not (b.get("connected") and b.get("subscriptionVerified")) or b.get("subscriptionExpired"):
            raise Problem("api.dot_offline")
        if not b.get("hasPendingChallenge") and not b.get("wakeVerified"):
            call(path+"/event-test",dict(bindingId=b["id"]))
        return handle(db,"state",data)
    if key=="grok" and op in ("routine","verify"):
        if not b.get("connected"):raise Problem("api.grok")
        routine=b.get("routine") or {}
        phase,_=grok_phase(info,b,previous[0],prefix.split("/")[1])
        if phase=="recovery":raise Problem("api.grok_recovery")
        if phase=="error" or data.get("bot")!=previous[0] or data.get("binding")!=b.get("id"):
            raise Problem("api.connection_changed")
        revision=routine.get("revision",0)
        if "revision" not in data:raise Problem("api.setup_changed")
        expected=data["revision"]
        if type(expected) not in (str,int) or str(expected)!=str(revision):raise Problem("api.connection_changed")
        if op=="routine":
            if phase=="checking":raise Problem("api.connection_changed")
            if not data.get("url") or not data.get("key"):raise Problem("api.invalid")
            call(path+"/routine",dict(botName=previous[1],bindingId=b["id"],expectedRevision=revision,
                 webhookUrl=data["url"],webhookKey=data["key"]),"PUT")
        else:
            if not routine.get("configured"):raise Problem("api.grok_setup")
            if phase=="rejected":
                # A late initial click must not retry another page's rejection.
                if data.get("grokAttempt")==grok_attempt(routine):
                    call(path+"/retry",dict(correlationId=routine["lastExchange"]["id"]))
            elif phase=="verify" and "grokAttempt" not in data:
                # Two dialogs can both read an empty exchange. Reserve the same
                # native intent even if the first ACK wins before the second POST.
                prior=routine.get("lastExchange")
                source=prior["id"] if prior else "initial"
                request=uuid.uuid5(uuid.NAMESPACE_URL,f"paperclip:grok:verify:{b['id']}:{revision}:{source}")
                call(path+"/verify",dict(bindingId=b["id"],requestId=str(request)))
        return handle(db,"state",data)
    phase="new"
    if b:
        phase="pairing"
        if b.get("connected"):phase="subscribe" if key=="dot" else "routine"
        if key=="dot" and b.get("subscriptionExpired"):phase="expired"
        if key=="dot" and b.get("hasPendingChallenge"):phase="checking"
        if (b.get("connected") and b.get("wakeVerified") and b["status"]=="ready" and info.get("agentLifecycleState")=="ready"
            and (key!="dot" or b.get("subscriptionVerified") is True and b.get("subscriptionExpired") is False)):phase="ready"
        if (key=="dot" and info.get("agentLifecycleState")=="verifying" and b.get("status")=="ready"
            and b.get("connected") is True and b.get("subscriptionVerified") is True
            and b.get("wakeVerified") is True and b.get("subscriptionExpired") is False):
            phase="checking"
    elif not info.get("canConfigureConnection"):phase="approval"
    result={"phase":phase,"agent":previous[0],"binding":b.get("id"),"hasGuide":reusable,"name":previous[1],"busy":bool(b.get("assignment")),"subscribed":bool(b.get("subscriptionVerified"))}
    if receipt and not b.get("assignment") and phase=="ready" and receipt[3]=="offered" and receipt[1]==b.get("id"):
        result["offerDotTools"]=True
    if key=="grok":
        routine=b["routine"] if isinstance(b.get("routine"),dict) else {}
        result.update(agent=previous[0],shared=previous[0]==shared_bot(db),bots=bots(db),binding=b.get("id"),revision=routine.get("revision",0),
                      queued=info.get("queuedTaskCount",0))
        if b.get("connected") or info.get("recoveryNeeded") or routine.get("recoveryNeeded"):
            result["phase"],wake=grok_phase(info,b,previous[0],prefix.split("/")[1])
            if wake:result["grokWake"]=wake
            if result["phase"]=="rejected":result["grokAttempt"]=grok_attempt(routine)
    return result



def run_reply(call,issue,latest_request=None):
    """Native runners may return their original summary instead of posting a comment."""
    agent=issue.get("assigneeAgentId")
    if not agent or issue.get("status") not in ("done","blocked","in_review"):return None
    uid=str(uuid.UUID(issue["id"]))
    after=(latest_request if latest_request is not None else issue.get("createdAt")) or ""
    runs=call("issues/"+uid+"/runs?view=recent")
    run=next((r for r in runs if r.get("agentId")==agent and r.get("status")=="succeeded"
              and (r.get("finishedAt") or "")>=after),None)
    if not run:return None
    run_id=str(uuid.UUID(run.get("runId") or run["id"]))
    detail=call("heartbeat-runs/"+run_id)
    if (detail.get("agentId")!=agent or detail.get("companyId")!=issue["companyId"]
        or detail.get("status","succeeded")!="succeeded"
        or (detail.get("nativeIssueId") or (detail.get("contextSnapshot") or {}).get("issueId"))!=uid):return None
    data=detail.get("resultJson")
    result=data.get("result") if isinstance(data,dict) else None
    body=result.get("summary") if isinstance(result,dict) else None
    if isinstance(body,str) and body.strip():
        return dict(id=run_id,agent=agent,body=body,at=run.get("finishedAt") or issue.get("updatedAt"))

def direct_tasks(db,op,data,assistant=False):
    """Personal chat can follow the owner's and Hermes' work, never a peer's private delegation."""
    if not allowed():raise Problem("api.paperclip_url")
    key=data["provider"]
    row=member(db,key,data.get("bot"))
    offline="api.grok_offline" if key=="grok" else "api.dot_offline"
    if not row:raise Problem(offline)
    agent=str(uuid.UUID(row[0]))
    hermes=read("team.json",{}).get("hermes")
    if assistant and hermes:
        actor=desktop.vault("paperclip-hermes")
        prefix="companies/"+actor["company"]+"/"
        def call(path,body=None):return desktop.pc(actor,path,body)
    else:prefix,call=management()
    def direct(issue):
        return (issue.get("companyId")==prefix.split("/")[1] and issue.get("assigneeAgentId")==agent
                and ((issue.get("createdByUserId") and not issue.get("createdByAgentId"))
                     or (hermes and issue.get("createdByAgentId")==hermes))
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
        if data.get("terminal_only") is True and issue["status"] not in ("done","blocked"):
            return brief(issue)
        messages=[dict(mine=True,text=issue.get("description") or issue["title"])]
        latest_request=issue.get("createdAt","")
        for c in call(path+"/comments?order=asc"):
            if c.get("deletedAt") or not c.get("body"):continue
            mine=bool((hermes and c.get("authorAgentId")==hermes) or
                      (not c.get("authorAgentId") and c.get("authorUserId")))
            if mine:latest_request=c.get("createdAt","")
            if mine or c.get("authorAgentId")==agent:
                messages.append(dict(mine=mine,text=c["body"],id=c["id"]))
        if messages[-1]["mine"]:
            result=run_reply(call,issue,latest_request)
            if result:messages.append(dict(mine=False,text=result["body"],id=result["id"]))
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
    if not allowed():
        if op=="list":return {"phase":"local"}
        raise Problem("api.paperclip_url")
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
        return {**info,**direct_tasks(db,"list",data,True)}
    if op=="read":return direct_tasks(db,"read",data,True)
    import studio
    import delivery
    target=delivery.address(db)
    sent=direct_tasks(db,"send",data,True)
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
    import studio, delivery
    delivery.schema(db)
    for uid,after,target,bot in db.execute("SELECT issue,after_id,target,bot FROM dot_delivery").fetchall():
        try:
            item=direct_tasks(db,"read",{"id":uid,"terminal_only":True,"provider":"grok" if bot else "dot","bot":bot},True)
            state=item["status"]
            if state not in ("done","blocked","cancelled"):continue
            answer=""
            if state!="cancelled":
                messages=item["messages"]
                start=next((i for i,m in enumerate(messages) if m.get("id")==after),None) if after else 0
                if start is None:continue
                answer=next((m["text"] for m in reversed(messages[start+1:]) if not m["mine"]),"")
                if not answer:continue
            # A blocker can ask for help without ending the subscription. A
            # later resolution with the same text should not repeat that notice.
            notice="member-"+uid+"-"+after+"-"+delivery.code(answer)
            if state=="blocked":
                if db.execute("SELECT 1 FROM forwards WHERE id=?",(delivery.code(notice),)).fetchone():continue
                claim="UPDATE dot_delivery SET target=target"
            else:
                claim="DELETE FROM dot_delivery"
            if db.execute(claim+" WHERE issue=? AND after_id=? AND target=?",(uid,after,target)).rowcount and answer:
                delivery.enqueue(db,notice,target,answer)
            db.commit()
        except (OSError,Problem,ValueError,KeyError,studio.Issue):
            db.rollback()
            continue
    delivery.flush(db)

def verify_assistant(db,checked):
    """Paperclip can exhaust its initial checks before a user chooses a model."""
    import studio
    cfg=studio.config(db)
    rev=cfg.get("rev")
    # The private operator session is checked by management. Public member
    # reachability does not determine whether Hermes can verify locally.
    if not rev or rev==checked or not cfg.get("active") or not cfg.get("model"):
        return checked
    agent=read("team.json",{}).get("hermes")
    if not agent or not SESSION.exists() or not studio.report(cfg)["online"]:return checked
    _,call=management(internal=True)
    path="agents/"+agent
    current=call(path)
    if (current.get("adapterType")=="hermes_gateway" and current.get("lifecycleState")=="verifying"
            and current.get("lifecycleError") and not current.get("lifecycleHolds")):
        call(path+"/lifecycle/retry",{})
    return rev

def watch_results(connect):
    import threading,time,delivery
    with connect() as db:
        delivery_schema(db)
        delivery.recover(db)
    def watch():
        checked=None
        retry_at=0
        while True:
            time.sleep(5)
            try:
                with connect() as db:deliver_ready(db)
            except Exception:
                print("Paperclip notification check unavailable",flush=True)
            if time.monotonic()>=retry_at:
                try:
                    with connect() as db:checked=verify_assistant(db,checked)
                except Exception:
                    retry_at=time.monotonic()+60
                    print("Paperclip assistant verification unavailable",flush=True)
    threading.Thread(target=watch,name="member-results",daemon=True).start()


