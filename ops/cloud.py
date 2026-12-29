"""Paperclip onboarding for the owner, plus direct tasks for the owner and assistant."""
import hashlib,json,os,uuid,time,sqlite3,re
from datetime import datetime
from http.client import HTTPException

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
DIRECT_CHAT_LABEL="cogniva.activity"
DIRECT_CHAT_VALUE="private-chat"
class Problem(Exception):pass
class ReadUnavailable(Problem):pass

def public_origin():
    return public_site.origin() if public_site.ENABLED else ORIGIN

def https_origin(origin):
    u=urlsplit(origin)
    return bool(u.scheme=="https" and u.hostname and not (u.username or u.password or u.path or u.query or u.fragment))

def allowed():
    return https_origin(public_origin())

def link_schema(db):
    if not public_site.ENABLED:return
    columns={row[1] for row in db.execute("PRAGMA table_info(external_members)")}
    for column in ("runner_origin","runner_binding"):
        if column not in columns:
            db.execute(f"ALTER TABLE external_members ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    if "runner_test_started" not in columns:
        db.execute("ALTER TABLE external_members ADD COLUMN runner_test_started REAL")

_started=time.time()

def runner_published_at(public):
    with (public_site.ROOT/"domain").open("r",encoding="ascii") as source:
        saved=source.read().strip()
        if public_site.valid(saved):saved="https://"+saved
        if saved==public:return os.fstat(source.fileno()).st_mtime

def site_changed(db,previous,current):
    # HTTP only pauses use of the same HTTPS endpoint. A change to the
    # endpoint itself requires a fresh receipt, even when returning to it.
    def endpoint(origin):
        return public_site.address(urlsplit(origin).hostname,"https",public_site.port("https",origin))
    if not public_site.ENABLED:return
    source,target=endpoint(previous),endpoint(current)
    if source==target:return
    try:stamp=runner_published_at(current)
    except FileNotFoundError:stamp=None
    db.execute("UPDATE external_members SET runner_origin=?,runner_test_started=?",
               (target,stamp if stamp is not None else time.time()))

def remember_runner_test(db,agent,binding,public):
    if not public_site.ENABLED:return
    try:
        if runner_published_at(public) is not None:return
    except FileNotFoundError:
        pass
    # Deployment port changes may leave no timestamp for this address in the
    # site file. Record the explicit test before the asynchronous native ACK.
    db.execute("""UPDATE external_members SET runner_origin=?,runner_binding=?,runner_test_started=?
                 WHERE agent=? AND runner_origin<>? AND runner_binding IN ('',?)""",
               (public,binding,time.time(),agent,public,binding))
    db.commit()

def runner_current(db,key,agent,company,b,public):
    """The server URL changes on Paperclip restart, even for clients still using the old URL."""
    if (not b.get("id") or b.get("agentId")!=agent or b.get("companyId")!=company
        or b.get("providerKind")!=("openai_dot" if key=="dot" else "grok_bot")):
        return False
    if not public_site.ENABLED:return True
    prior,binding,test_started=db.execute(
        "SELECT runner_origin,runner_binding,runner_test_started FROM external_members WHERE agent=?",
        (agent,)).fetchone()
    if binding and binding!=b["id"]:return False
    if prior==public:
        if test_started is None:return True
        changed=test_started
    else:
        # Pre-upgrade installations without a published override still use the original address.
        try:
            changed=runner_published_at(public)
        except FileNotFoundError:
            changed=0 if not prior and public==public_site.ORIGIN else None
        if changed is None:changed=_started
    if changed:
        routine=b.get("routine") or {}
        proof=b.get("readyAt") if key=="dot" else routine.get("verifiedAt")
        if key=="grok" and not proof:
            last=routine.get("lastExchange") or {}
            if last.get("kind")=="verify" and last.get("status")=="acknowledged":
                proof=last.get("acknowledgedAt")
        try:
            verified=datetime.fromisoformat(proof.replace("Z","+00:00"))
            if not verified.tzinfo or not changed<verified.timestamp()<=time.time():return False
        except (ValueError,TypeError,AttributeError,OverflowError):return False
    if public_origin()!=public:return False
    # Status is also used from a query-only workspace connection. Recheck
    # the observed slot instead of making readiness depend on a prior reader.
    return bool(db.execute("""SELECT 1 FROM external_members WHERE agent=?
                         AND runner_origin=? AND runner_binding=? AND runner_test_started IS ?""",
                           (agent,prior,binding,test_started)).fetchone())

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
            if e.code==401:raise Problem("api.paperclip_session_expired") from None
            if e.code==403:raise Problem("api.paperclip_forbidden") from None
            if e.code>=500 and (data is not None or method=="DELETE"):raise Problem("api.member_unconfirmed") from None
            if e.code==409:raise Problem("api.connection_changed") from None
            if req.get_method()=="GET" and (e.code==404 or e.code>=500):
                raise ReadUnavailable("api.paperclip_request") from None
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

def grok_roster(db,agent=None):
    shared=shared_bot(db)
    return dict(bots=bots(db),sharedBot=shared or "",shared=bool(shared and shared==agent))

def member(db,key,bot):
    if key=="grok" and bot:
        row=db.execute("""SELECT agent,name FROM external_members
                        WHERE agent=? AND (kind='grok' OR kind LIKE 'grok:%') ORDER BY rowid LIMIT 1""",(bot,)).fetchone()
        if row:return row
        raise Problem("api.grok_changed")
    return db.execute("SELECT agent,name FROM external_members WHERE kind=?",(key,)).fetchone()

def bind_tools(call,prefix,key,agent,*,renew=False,inspect=False):
    team=read("team.json",{})
    profile=team.get("profiles",{}).get(key)
    if not profile:
        if renew or team:raise Problem("api.connection_changed")
        return
    path=prefix+"tools/profiles/"+str(uuid.UUID(profile))
    target=dict(targetType="agent",targetId=agent)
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
            grant=link.get("id")
    if found!=1 or matches>1 or (renew and not matches):raise Problem("api.connection_changed")
    if inspect:
        if matches and not grant:raise Problem("api.connection_changed")
        return json.dumps([profile,grant if matches else None])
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

def require_current(ok):
    if not ok:raise Problem("api.connection_changed")

def dot_empty(call,prefix,agent):
    import hashlib,team
    company=prefix.split("/")[1]
    pid=read("team.json",{})["profiles"]["dot"]
    profiles=call(prefix+"tools/profiles")["profiles"]
    rows=[p for p in profiles if p["id"]==pid]
    require_current(len(rows)==1)
    profile=rows[0]
    cid=str(uuid.UUID(profile["metadata"]["connectionId"]))
    require_current(profile["companyId"]==company and profile["profileKey"]=="app:"+cid
        and profile["metadata"]==dict(source="app_gallery_finish",connectionId=cid)
        and profile["name"]=="Cogniva dot" and profile["status"]=="active" and profile["defaultAction"]=="deny")
    require_current(len(profile["bindings"])==1)
    gw=profile["bindings"][0]
    require_current(gw["companyId"]==company and gw["profileId"]==pid and gw["targetType"]=="gateway"
        and gw["priority"]==10 and gw["metadata"]=={"source":"named_mcp_gateway"})
    require_current(not any(b["targetType"]=="company" or b["targetType"]=="agent" and b["targetId"]==agent
        for p in profiles for b in p["bindings"]))
    base="tool-connections/"+cid
    c=call(base)
    require_current(c["id"]==cid and c["companyId"]==company and c["enabled"] is True and c["status"]=="active"
        and c["name"]=="Cogniva dot" and c["transport"]=="mcp_remote" and c["connectionPurpose"]=="tool"
        and c["authKind"]=="api_key" and c["config"]==c["transportConfig"]
        and c["config"]["url"]=="http://web:8080/internal/team/dot" and c["installs"]==[])
    require_current(profile["newToolsPendingCount"]==0 and c["healthStatus"]=="ok"
        and c["ownership"]=="customer" and c["connectionKind"]=="managed"
        and c["credentialSource"]=="paperclip_vault" and c["credentialPolicy"]=="shared"
        and not any(c.get(k) for k in ("externalCredential","hasSavedOAuthClientSecret","agentInstructions","lastError","createdByAgentId"))
        and c["config"]==dict(url="http://web:8080/internal/team/dot",mcpProtocolVersion="2025-11-25",
            agentAccessConfigured=True,mcpAgentAccessConfigured=True))
    gates=[g for g in call(prefix+"tools/gateways")["gateways"] if g["id"]==gw["targetId"]]
    require_current(len(gates)==1 and gates[0]["profileId"]==pid and gates[0]["companyId"]==company
        and gates[0]["name"]=="Cogniva dot" and gates[0]["status"]=="active")
    require_current(len(c["credentialRefs"])==1)
    sid=str(uuid.UUID(c["credentialRefs"][0]["secretId"]))
    require_current(c["credentialRefs"]==[dict(name="team",key="Authorization",placement="header",prefix="Bearer ",secretId=sid)]
        and c["credentialSecretRefs"]==[dict(configPath="team",required=True,secretId=sid)])
    auth=call(base+"/grants")
    require_current(len(auth["grants"])==1 and auth["capabilities"]["canConfigure"] is True
        and auth["capabilities"]["canViewOtherPersonalIdentities"] is True and auth["currentUserId"]
        and [m["userId"] for m in auth["members"]]==[auth["currentUserId"]]==[c["createdByUserId"]])
    grant=auth["grants"][0]
    require_current(grant["companyId"]==company and grant["connectionId"]==cid and grant["kind"]=="organization"
        and grant["status"]=="active" and grant["isDefault"] is True and grant["credentialSecretRefs"]==c["credentialSecretRefs"]
        and not any(grant.get(k) for k in ("externalCredential","providerTenant","subjectUserId","subjectAgentId","members","delegations","revokedAt")))
    cat=call(base+"/catalog")["catalog"]
    expected={t["name"]:t for t in team.catalog("dot")}
    require_current(len(cat)==len(expected)==len(profile["entries"])==14 and {e["name"] for e in cat}==set(expected))
    for e in cat:
        spec=expected[e["name"]]
        ro=spec["annotations"]["readOnlyHint"]
        require_current(e["toolName"]==e["name"] and e["outputSchema"] is None
            and all(e[k]==spec[k] for k in ("description","inputSchema","annotations"))
            and e["isReadOnly"] is ro and e["isWrite"] is (not ro) and e["isDestructive"] is False
            and e["riskLevel"]==("read" if ro else "write"))
    ids={e["id"] for e in cat if e["connectionId"]==cid and e["companyId"]==company
        and e["applicationId"]==c["applicationId"] and e["status"]=="active" and e["entryKind"]=="tool"
        and e["quarantinedAt"] is None}

    require_current(len(ids)==len(cat) and ids=={e["catalogEntryId"] for e in profile["entries"]
        if e["selectorType"]=="catalog_entry" and e["effect"]=="include" and e["conditions"] is None
        and not e.get("toolName") and not e.get("riskLevel") and e["profileId"]==pid and e["connectionId"]==cid and e["companyId"]==company and e["applicationId"]==c["applicationId"]})
    require_current(call(base+"/installs")==dict(connectionId=cid,installs=[]))
    snapshot=[c["config"],c["credentialRefs"],c["credentialSecretRefs"],sorted(e["id"] for e in profile["entries"]),gw["id"]]
    return json.dumps(dict(company=company,connection=cid,profile=pid,gateway=gw["targetId"],grant=grant["id"],agentBindings=[],installs=[],
        allowed={e["name"]:e["id"] for e in cat},digest=hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()),sort_keys=True)

def dot_owned(rows,cid,company,agent):
    require_current(len(rows)==1 and rows[0]["connectionId"]==cid and rows[0]["companyId"]==company
        and rows[0]["targetType"]=="agent" and rows[0]["targetId"]==agent and rows[0]["id"])
    return rows[0]["id"]

def dot_install(db,call,prefix,path,receipt,data):
    require_current(receipt and receipt[3]=="offered")
    agent,binding,proof,_,_=receipt
    require_current(binding and data.get("binding")==binding and data.get("bot")==agent)
    require_current(dot_empty(call,prefix,agent)==proof)
    cid=json.loads(proof)["connection"]
    company=prefix.split("/")[1]
    base="tool-connections/"+cid+"/installs"
    info=call(path)
    b=info.get("binding") or {}
    require_current(info.get("enabled") is True and info.get("agentLifecycleState")=="ready" and b.get("id")==binding
        and info.get("agentStatus") in ("idle","running","active")
        and b["agentId"]==agent and b["companyId"]==company and b["providerKind"]=="openai_dot"
        and b["connected"] is True and b["status"]=="ready" and b["wakeVerified"] is True
        and b["subscriptionVerified"] is True and b["subscriptionExpired"] is False and not b.get("assignment"))
    # No native CAS. Consume once, before dispatch. An unknown outcome needs
    # operator review in Paperclip, never replay it on refresh or retry.
    require_current(db.execute("UPDATE dot_first SET state='sent' WHERE state='offered' AND binding=?",(binding,)).rowcount==1)
    db.commit()
    result=call(base,dict(installs=[dict(targetType="agent",targetId=agent)]),"PUT")
    installed=dot_owned(result["installs"],cid,company,agent)
    db.execute("UPDATE dot_first SET state='installed',installation=?",(installed,))
    db.commit()
    require_current(dot_owned(call(base)["installs"],cid,company,agent)==installed)

def dot_install_state(call,receipt):
    agent,_,raw,state,installed=receipt
    if state!="installed":return state
    try:
        proof=json.loads(raw)
        cid=canonical(proof["connection"])
        rows=call("tool-connections/"+cid+"/installs")["installs"]
        if rows==[]:return "revoked"
        if installed and dot_owned(rows,cid,proof["company"],agent)==installed:return "installed"
    except (Problem,OSError,KeyError,TypeError,ValueError):pass
    return "sent"  # Unknown ownership is never an invitation to install again.

def dot_revoke(db,call,receipt):
    agent,binding,raw,state,installed=receipt
    proof=json.loads(raw)
    cid=proof["connection"]
    base="tool-connections/"+cid+"/installs"
    rows=call(base)["installs"]
    if rows:
        # An unknown PUT or a later replacement is not ours to delete.
        if not installed:raise Problem("api.member_cleanup")
        require_current(installed and dot_owned(rows,cid,proof["company"],agent)==installed)
        require_current(call(base,dict(installs=[]),"PUT")["installs"]==[] and call(base)["installs"]==[])
    db.execute("UPDATE dot_first SET state='revoked'")
    db.commit()

import threading
_dot_change=threading.Lock()
_grok_change=threading.Lock()

def resolve_approval(data):
    action=data.get("decision")
    if action not in ("approve","reject") or data.get("confirm")!="1" or not data.get("updatedAt"):
        raise Problem("api.invalid")
    key=canonical(data.get("id"))
    prefix,call=management()
    path="approvals/"+key
    def current():
        item=call(path)
        require_current(item.get("companyId")==prefix.split("/")[1] and item.get("id")==key)
        return item
    before=current()
    require_current(before.get("status")=="pending" and before.get("updatedAt")==data["updatedAt"])
    try:call(path+"/"+action,{})
    except (OSError,Problem) as exc:
        if isinstance(exc,Problem) and str(exc)!="api.member_unconfirmed":raise
    # A committed decision can outlive its HTTP response. Never repeat the POST.
    after=current()
    if after.get("status")!={"approve":"approved","reject":"rejected"}[action]:
        raise Problem("api.member_unconfirmed")
    return dict(id=key,status=after["status"])

def recovery_marker(b):
    routine=b.get("routine") or {}
    last=routine.get("lastExchange") or {}
    return uuid.uuid5(uuid.NAMESPACE_URL,json.dumps([b.get("id"),routine.get("revision"),last.get("id"),
                      last.get("status"),routine.get("verifiedAt")])).hex

def approval_state(call,prefix,agent,approval):
    result=dict(phase="approval",agent=agent)
    if approval:
        key=canonical(approval)
        result["approvalId"]=key
        try:item=call("approvals/"+key)
        except (Problem,OSError):return result
        if (item.get("id")==key and item.get("companyId")==prefix.split("/")[1] and item.get("status")=="pending"
            and (item.get("payload") or {}).get("agentId")==agent):result["approvalUpdatedAt"]=item.get("updatedAt")
    return result

def handle(db,op,data,*,include_roster=True):
    if data.get("provider")=="grok" and op in ("routine","verify","recover","invite","disconnect"):
        # Never queue an old click behind a credential replacement or failed test.
        if not _grok_change.acquire(blocking=False):raise Problem("api.connection_changed")
        try:return _handle(db,op,data)
        finally:_grok_change.release()
    if data.get("provider")=="dot" and op in ("invite","disconnect","install-dot","event-test"):
        if not _dot_change.acquire(blocking=False):raise Problem("api.connection_changed")
        try:return _handle(db,op,data)
        finally:_dot_change.release()
    return _handle(db,op,data,include_roster=include_roster)

def _handle(db,op,data,*,include_roster=True):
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
    if op=="approval":return resolve_approval(data)
    if op=="recover" and data.get("provider")!="grok":raise Problem("api.invalid")
    key=data.get("provider")
    if key not in LABELS:raise Problem("api.member_type")
    if op in ("list","read","send","chat-folder","chat-move","chat-archive"):
        return direct_tasks(db,op,data)
    previous=member(db,key,data.get("bot"))
    if key=="dot" and data.get("bot") and (not previous or data["bot"]!=previous[0]):
        raise Problem("api.connection_changed")
    if not previous and op=="state":
        if key=="grok" and include_roster:return dict(phase="new",**grok_roster(db))
        return {"phase":"new"}
    if not previous and op!="invite":raise Problem("api.member_type")
    has_log=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='member_revocations'").fetchone()
    revoke=db.execute("SELECT company,binding,grant_ref FROM member_revocations WHERE agent=?",
                      (previous[0],)).fetchone() if previous and has_log else None
    if revoke:
        if op=="state":
            roster=grok_roster(db,previous[0]) if key=="grok" and include_roster else {}
            return dict(phase="error",agent=previous[0],name=previous[1],binding=revoke[1],cleanup=True,**roster)
        if op!="disconnect":raise Problem("api.member_cleanup")
    receipt=dot_receipt(db) if key=="dot" else None
    if receipt:require_current(previous and receipt[0]==previous[0])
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
        if key=="grok" and data.get("route")=="shared" and "previousShared" in data:
            require_current(data["previousShared"]==(shared_bot(db) or ""))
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
            db.execute("INSERT OR IGNORE INTO external_members(kind,agent,name) VALUES(?,?,?)",(slot,*previous))
            if db.execute("SELECT agent FROM external_members WHERE kind=?",(slot,)).fetchone()[0]!=previous[0]:
                raise Problem("api.connection_changed")
            if first:
                dot_record(db,agent["id"],None,None,"initial")
                receipt=dot_receipt(db)
            db.commit()
        # Record the new identity before reading the tool configuration. Pin
        # the first verified empty snapshot before approval or code issuance.
        if receipt and receipt[3]=="initial" and receipt[2] is None:
            require_current(old is None and invitation.get("binding") is None)
            proof=dot_empty(call,prefix,agent["id"])
            db.execute("UPDATE dot_first SET proof=? WHERE state='initial' AND proof IS NULL",(proof,))
            db.commit()
            receipt=dot_receipt(db)
        if invitation.get("approvalId"):return approval_state(call,prefix,agent["id"],invitation["approvalId"])
    if not previous:return {"phase":"new"}
    path=binding(previous[0])
    try:info=call(path)
    except (OSError,HTTPException,ReadUnavailable):
        if op!="state" or key!="grok" or not include_roster:raise
        # The selected Bot's native status and the locally registered choices are independent.
        return dict(phase="error",agent=previous[0],name=previous[1],reason="api.paperclip_read",
                    **grok_roster(db,previous[0]))
    b=info.get("binding") or {}
    if not info.get("enabled") and op!="disconnect":
        if key=="grok":
            roster=grok_roster(db,previous[0]) if include_roster else {}
            return dict(phase="disabled",agent=previous[0],name=previous[1],**roster)
        return {"phase":"disabled"}
    public=public_origin()
    switching=info.get("resourceUrl")!=public+"/mcp/runner"
    if switching and op!="disconnect" and not (public_site.ENABLED and op=="state" and b.get("connected")):
        raise Problem("api.paperclip_host")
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
    if not reusable and op not in ("state","guide"):_pending.pop(previous[0],None)
    if not revoke and receipt and receipt[3]=="revoking" and "binding" in info and info["binding"] is None:
        if op=="state":return dict(phase="error",agent=receipt[0],binding=receipt[1],name=previous[1],cleanup=True)
        if op=="disconnect":
            require_current(data.get("bot")==receipt[0] and data.get("binding")==receipt[1])
            dot_revoke(db,call,receipt)
            return {"ok":True}
    if op=="disconnect":
        agent=previous[0]
        company=prefix.split("/")[1]
        expected=data.get("binding")
        if (data.get("bot")!=agent or not expected or "binding" not in info
            or revoke and (revoke[0]!=company or revoke[1]!=expected)
            or not revoke and not b
            or b and (b.get("id")!=expected or b.get("agentId")!=agent or b.get("companyId")!=company
                      or b.get("providerKind")!=("grok_bot" if key=="grok" else "openai_dot"))):
            raise Problem("api.connection_changed")
        if b.get("assignment") or info.get("queuedTaskCount"):raise Problem("api.wait_task")
        cleanup=receipt and receipt[3] in ("installed","sent","revoking")
        if cleanup:require_current(receipt[1]==expected and receipt[0]==agent)
        if revoke:grant=revoke[2]
        else:
            grant=None if receipt or unbound else bind_tools(call,prefix,key,agent,inspect=True)
            db.execute("INSERT INTO member_revocations VALUES(?,?,?,?)",(agent,company,expected,grant))
            if receipt:db.execute("UPDATE dot_first SET state=?",("revoking" if cleanup else "revoked",))
            if key=="grok":db.execute("DELETE FROM grok_route WHERE agent=?",(agent,))
            db.commit()
        _pending.pop(agent,None)
        if b:
            call(path,None,"DELETE")
            if call(path).get("binding",False) is not None:raise Problem("api.member_cleanup")
        if cleanup:dot_revoke(db,call,receipt)
        if grant:
            pid,link=json.loads(grant)
            empty=json.dumps([pid,None])
            current=bind_tools(call,prefix,key,agent,inspect=True)
            if current!=empty:
                if current!=grant or not link:raise Problem("api.member_cleanup")
                call(prefix+"tools/profiles/"+pid+"/unbind",dict(targetType="agent",targetId=agent))
                if bind_tools(call,prefix,key,agent,inspect=True)!=empty:raise Problem("api.member_cleanup")
        db.execute("DELETE FROM member_revocations WHERE agent=? AND binding=?",(agent,expected))
        db.commit()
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
            if unbound and b:require_current(b["id"]==unbound[1])
            empty=bind_tools(call,prefix,key,previous[0],renew=bool(b) and not unbound)
            if unbound:require_current(empty)
        pair=call(path,{"replaceBindingId":b["id"]} if b else {})
        item=remember(previous[0],public,pair)
        if public_site.ENABLED:
            db.execute("UPDATE external_members SET runner_origin=?,runner_binding=?,runner_test_started=NULL WHERE agent=?",
                       (public,pair["bindingId"],previous[0]))
        if receipt:
            if offer:
                db.execute("UPDATE dot_first SET state='offered',binding=?,proof=?",(pair["bindingId"],proof))
            else:db.execute("UPDATE dot_first SET state='closed'")
            db.commit()
        elif key=="dot" and empty:
            if unbound:db.execute("UPDATE dot_first SET binding=? WHERE state='unbound'",(pair["bindingId"],))
            else:dot_record(db,previous[0],pair["bindingId"],None,"unbound")
            db.commit()
        if key=="grok":
            if not b and data.get("route")=="shared":
                db.execute("INSERT OR REPLACE INTO grok_route VALUES(1,?)",(previous[0],))
            elif not b and data.get("route")=="named":db.execute("DELETE FROM grok_route WHERE agent=?",(previous[0],))
            db.commit()
        return dict(phase="pairing",name=previous[1],agent=previous[0],binding=pair.get("bindingId"),**item)
    if op=="install-dot":
        if public_site.ENABLED and handle(db,"state",data)["phase"]!="ready":raise Problem("api.connection_changed")
        require_current(key=="dot" and receipt and receipt[1]==b.get("id"))
        dot_install(db,call,prefix,path,receipt,data)
        return handle(db,"state",data)
    if op=="event-test" and key=="dot":
        if not b.get("id") or data.get("bot")!=previous[0] or data.get("binding")!=b["id"]:
            raise Problem("api.connection_changed")
        if not (b.get("connected") and b.get("subscriptionVerified")) or b.get("subscriptionExpired"):
            raise Problem("api.dot_offline")
        if not b.get("hasPendingChallenge") and (not b.get("wakeVerified") or
                public_site.ENABLED and handle(db,"state",data)["phase"]=="reconnect"):
            remember_runner_test(db,previous[0],b["id"],public)
            call(path+"/event-test",dict(bindingId=b["id"]))
        return handle(db,"state",data)
    if key=="grok" and op=="recover":
        routine=b.get("routine") or {}
        require_current(data.get("confirm")=="1" and data.get("bot")==previous[0] and b.get("id")
            and data.get("binding")==b["id"] and b.get("agentId")==previous[0] and b.get("companyId")==prefix.split("/")[1]
            and b.get("providerKind")=="grok_bot" and b.get("connected") is True and not b.get("assignment")
            and info.get("canConfigureConnection") is True and routine.get("bindingId")==b["id"]
            and str(data.get("revision"))==str(routine.get("revision")) and data.get("recovery")==recovery_marker(b)
            and grok_phase(info,b,previous[0],prefix.split("/")[1])[0]=="recovery")
        try:call(path+"/recover",dict(inspectedRemoteWork=True))
        except (OSError,Problem) as exc:
            if isinstance(exc,Problem) and str(exc)!="api.member_unconfirmed":raise
        fresh=handle(db,"state",data)
        if fresh.get("binding")!=b["id"] or fresh.get("phase")!="verify":raise Problem("api.member_unconfirmed")
        return fresh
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
                    remember_runner_test(db,previous[0],b["id"],public)
                    call(path+"/retry",dict(correlationId=routine["lastExchange"]["id"]))
            elif "grokAttempt" not in data and (phase=="verify" or (
                    phase=="ready" and public_site.ENABLED and
                    not runner_current(db,key,previous[0],prefix.split("/")[1],b,public))):
                # Two dialogs can both read an empty exchange. Reserve the same
                # native intent even if the first ACK wins before the second POST.
                prior=routine.get("lastExchange")
                source=prior["id"] if prior else "initial"
                request=uuid.uuid5(uuid.NAMESPACE_URL,f"paperclip:grok:verify:{b['id']}:{revision}:{source}")
                remember_runner_test(db,previous[0],b["id"],public)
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
    if phase=="approval":
        invitation=call(url) or {}
        if (invitation.get("agent") or {}).get("id")==previous[0]:
            result.update(approval_state(call,prefix,previous[0],invitation.get("approvalId")))
    if receipt and receipt[3] in ("sent","installed","revoking"):result["dotTools"]=dot_install_state(call,receipt)
    if receipt and not b.get("assignment") and phase=="ready" and receipt[3]=="offered" and receipt[1]==b.get("id"):
        result["offerDotTools"]=True
    if key=="grok":
        routine=b["routine"] if isinstance(b.get("routine"),dict) else {}
        result.update(revision=routine.get("revision",0),queued=info.get("queuedTaskCount",0))
        if include_roster:result.update(grok_roster(db,previous[0]))
        if b.get("connected") or info.get("recoveryNeeded") or routine.get("recoveryNeeded"):
            result["phase"],wake=grok_phase(info,b,previous[0],prefix.split("/")[1])
            if wake:result["grokWake"]=wake
            if (result["phase"]=="recovery" and not result["busy"] and b.get("connected")
                and info.get("canConfigureConnection") and routine.get("bindingId")==b.get("id")):
                result["recovery"]=recovery_marker(b)
            if result["phase"]=="rejected":result["grokAttempt"]=grok_attempt(routine)
    if result["phase"]=="ready" and info.get("agentStatus","idle") not in ("idle","running","active"):
        result.pop("offerDotTools",None)
        result["phase"]="error"
    if switching or (result["phase"]=="ready" and not runner_current(db,key,previous[0],prefix.split("/")[1],b,public)):
        result.pop("offerDotTools",None)
        if key=="grok" and not switching and result["phase"]=="ready" and not result["busy"]:
            result["canVerifyReconnect"]=True
        result.update(phase="reconnect",endpoint=public+"/mcp/runner")
    return result



def instant(value):
    try:
        stamp=datetime.fromisoformat(value.replace("Z","+00:00"))
        if stamp.tzinfo:return stamp.timestamp()
    except (ValueError,TypeError,AttributeError,OverflowError):pass

def run_reply(call,issue,latest_request=None):
    """A run finishing late cannot answer a question asked after it started."""
    agent=issue.get("assigneeAgentId")
    if not agent or issue.get("status") not in ("done","blocked","in_review"):return None
    uid=str(uuid.UUID(issue["id"]))
    after=instant(latest_request or issue.get("createdAt"))
    if latest_request and after is None:return None
    runs=call("issues/"+uid+"/runs?view=recent")
    candidates=[]
    for run in runs:
        if (run.get("agentId")!=agent or run.get("companyId",issue["companyId"])!=issue["companyId"]
            or run.get("nativeIssueId",uid)!=uid):continue
        start=instant(run.get("startedAt") or run.get("createdAt"))
        if after is not None and (start is None or start<after):continue
        candidates.append((start or 0,run))
    if not candidates:return None
    candidates.sort(key=lambda pair:pair[0],reverse=True)
    if len(candidates)>1 and candidates[0][0]==candidates[1][0]:return None
    run=candidates[0][1]
    if run.get("status")!="succeeded":return None
    run_id=str(uuid.UUID(run.get("runId") or run["id"]))
    detail=call("heartbeat-runs/"+run_id)
    if (detail.get("agentId")!=agent or detail.get("companyId")!=issue["companyId"]
        or detail.get("id",run_id)!=run_id or detail.get("status","succeeded")!="succeeded"
        or (detail.get("nativeIssueId") or (detail.get("contextSnapshot") or {}).get("issueId"))!=uid):return None
    data=detail.get("resultJson")
    result=data.get("result") if isinstance(data,dict) else None
    body=result.get("summary") if isinstance(result,dict) else None
    if isinstance(body,str) and body.strip():
        return dict(id=run_id,agent=agent,body=body,at=run.get("finishedAt") or issue.get("updatedAt"))

def newer_summary(result,comment_time):
    if not result:return False
    if not comment_time:return True
    latest=instant(comment_time)
    finished=instant(result.get("at"))
    return latest is not None and finished is not None and finished>latest

def canonical(value,error="api.connection_changed"):
    try:return str(uuid.UUID(value))
    except (ValueError,TypeError,AttributeError):raise Problem(error) from None

def reserve(db,request,scope,company,actor,target,text,parent=None,revision=None,*,check=False):
    # Only a digest of the intent and opaque references survive a lost reply.
    if check and not request:raise Problem("api.member_unconfirmed")
    request=canonical(request) if request else str(uuid.uuid4())
    signature=hashlib.sha256(json.dumps([scope,company,actor,target,text,parent,revision]).encode()).hexdigest()
    created=False
    if not check:
        created=db.execute("""INSERT OR IGNORE INTO member_requests(request,signature,scope,parent,target)
            VALUES(?,?,?,?,?)""",(request,signature,scope,parent,target)).rowcount
        db.commit()
    row=db.execute("SELECT signature,receipt FROM member_requests WHERE request=?",(request,)).fetchone()
    if not row or row[0]!=signature:raise Problem("api.member_unconfirmed" if check else "api.connection_changed")
    return request,not created,row[1]

def recorded(db,request,issue,receipt):
    try:
        changed=db.execute("""UPDATE member_requests SET issue=?,receipt=?
            WHERE request=? AND (receipt IS NULL OR receipt=?)""",(issue,receipt,request,receipt)).rowcount
        if not changed:raise Problem("api.member_unconfirmed")
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        raise Problem("api.member_unconfirmed") from None

def assistant_identity():
    try:mapping=read("team.json",{})
    except (OSError,ValueError):raise Problem("api.member_identity") from None
    if not isinstance(mapping,dict) or not mapping.get("hermes") or not mapping.get("company"):raise Problem("api.member_identity")
    try:actor=desktop.vault("paperclip-hermes")
    except (OSError,KeyError,ValueError,RuntimeError):raise Problem("api.member_identity") from None
    if (not isinstance(actor,dict) or not actor.get("token") or actor.get("agent")!=mapping["hermes"]
        or actor.get("company")!=mapping["company"]):raise Problem("api.member_identity")
    return actor,mapping

def direct_tasks(db,op,data,assistant=False):
    if "checkOnly" in data and data["checkOnly"] not in ("1","0",True,False):raise Problem("api.invalid")
    if op!="send" or data.get("checkOnly") in ("1",True):return _direct(db,op,data,assistant)
    lock=_dot_change if data.get("provider")=="dot" else _grok_change
    if not lock.acquire(blocking=False):raise Problem("api.connection_changed")
    try:return _direct(db,op,data,assistant)
    finally:lock.release()

def _direct(db,op,data,assistant):
    """Personal chat can follow the owner's and Hermes' work, never a peer's private delegation."""
    if not allowed():raise Problem("api.paperclip_url")
    key=data["provider"]
    row=member(db,key,data.get("bot"))
    offline="api.grok_offline" if key=="grok" else "api.dot_offline"
    if not row:raise Problem(offline)
    agent=str(uuid.UUID(row[0]))
    if key=="dot" and data.get("bot") and data["bot"]!=agent:raise Problem("api.dot_changed")
    if assistant:
        actor,mapping=assistant_identity()
        prefix="companies/"+actor["company"]+"/"
        def call(path,body=None):
            try:return desktop.pc(actor,path,body)
            except HTTPError as exc:
                if exc.code in (401,403):raise Problem("api.member_identity") from None
                raise
    else:prefix,call=management()
    company=prefix.split("/")[1]
    if not assistant:
        try:mapping=read("team.json",{})
        except (OSError,ValueError):mapping={}
        if not isinstance(mapping,dict):mapping={}
    hermes=mapping.get("hermes") if mapping.get("company")==company else None
    author=hermes if assistant else None
    owner=mapping.get("owner") if mapping.get("company")==company else None
    def direct(issue):
        if (issue.get("companyId")!=company or issue.get("assigneeAgentId")!=agent or issue.get("parentId")
            or issue.get("hiddenAt") or issue.get("deletedAt")):return False
        if issue.get("createdByUserId"):
            if issue.get("createdByAgentId") or owner and issue["createdByUserId"]!=owner:return False
            if owner and not assistant:return True  # Owner's pre-upgrade history.
        elif not hermes or issue.get("createdByAgentId")!=hermes:return False
        return bool(db.execute("SELECT 1 FROM member_requests WHERE scope='direct' AND receipt=? AND target=?",
                               (issue.get("id"),agent)).fetchone())
    def brief(i):
        item=dict(id=i["id"],number=i.get("identifier"),title=i["title"],status=i["status"],updated=i.get("updatedAt"))
        if not assistant:
            layout=db.execute("""SELECT folder,archived FROM member_chat_layout
                             WHERE company=? AND agent=? AND issue=?""",(*folder_scope,i["id"])).fetchone()
            item["folder"],item["archived"]=layout or ("",0)
        return item
    folder_scope=(company,agent)
    def folders():
        return [name for name, in db.execute(
            "SELECT name FROM member_chat_folders WHERE company=? AND agent=? ORDER BY name COLLATE NOCASE",folder_scope)]
    def change_layout():
        state=handle(db,"state",{"provider":key,"bot":agent})
        if not state.get("binding") or data.get("binding")!=state["binding"]:
            raise Problem("api.connection_changed")
        if op in ("chat-folder","chat-move"):
            folder=data.get("folder")
            if not isinstance(folder,str) or len(folder.strip())>44:
                raise Problem("api.invalid")
            folder=folder.strip()
        if op=="chat-folder":
            if not folder:raise Problem("api.invalid")
            db.execute("INSERT OR IGNORE INTO member_chat_folders VALUES(?,?,?)",(*folder_scope,folder))
        elif op=="chat-move":
            if folder and folder not in folders():raise Problem("api.invalid")
            db.execute("""INSERT INTO member_chat_layout(company,agent,issue,folder) VALUES(?,?,?,?)
                       ON CONFLICT(company,agent,issue) DO UPDATE SET folder=excluded.folder""",
                       (*folder_scope,issue_id,folder))
        else:
            enabled=data.get("enabled")
            if enabled not in ("0","1"):raise Problem("api.invalid")
            db.execute("""INSERT INTO member_chat_layout(company,agent,issue,archived) VALUES(?,?,?,?)
                       ON CONFLICT(company,agent,issue) DO UPDATE SET archived=excluded.archived""",
                       (*folder_scope,issue_id,int(time.time()) if enabled=="1" else 0))
        return {"ok":True}
    if op=="chat-folder":return change_layout()
    if op=="list":
        try:offset=int(data.get("offset") or 0)
        except (ValueError,TypeError):raise Problem("api.invalid") from None
        if offset<0:raise Problem("api.invalid")
        rows=call(prefix+f"issues?assigneeAgentId={agent}&limit=50&offset={offset}")
        if isinstance(rows,dict):rows=rows["issues"]
        result=dict(items=[brief(i) for i in rows if direct(i)],more=len(rows)==50)
        if not assistant:result["folders"]=folders()
        return result
    issue_id=data.get("id","")
    if issue_id:
        try:path="issues/"+str(uuid.UUID(issue_id))
        except (ValueError,AttributeError):raise Problem("api.invalid") from None
        issue=call(path)
        if issue["id"]!=issue_id or not direct(issue):raise Problem("api.grok_changed" if key=="grok" else "api.dot_changed")
    if op in ("chat-move","chat-archive"):
        if not issue_id:raise Problem("api.invalid")
        return change_layout()
    if op=="read":
        if not issue_id:raise Problem("api.invalid")
        if data.get("terminal_only") is True and issue["status"] not in ("done","blocked"):
            return brief(issue)
        messages=[dict(mine=True,text=issue.get("description") or issue["title"])]
        latest_request=issue.get("createdAt","")
        last_reply=None
        for c in call(path+"/comments?order=asc"):
            if (c.get("deletedAt") or not c.get("body") or c.get("companyId",company)!=company
                or c.get("issueId",issue_id)!=issue_id):continue
            mine=bool((hermes and c.get("authorAgentId")==hermes) or
                      (not c.get("authorAgentId") and c.get("authorUserId") and (not owner or c["authorUserId"]==owner)))
            if mine:latest_request=c.get("createdAt","")
            elif c.get("authorAgentId")==agent:last_reply=c.get("createdAt")
            if mine or c.get("authorAgentId")==agent:
                messages.append(dict(mine=mine,text=c["body"],id=c["id"]))
        result=run_reply(call,issue,latest_request)
        if newer_summary(result,last_reply) and (messages[-1]["mine"] or result["body"]!=messages[-1]["text"]):
            messages.append(dict(mine=False,text=result["body"],id=result["id"]))
        return dict(**brief(issue),messages=messages)
    text=data.get("prompt","").strip()
    if op!="send" or not text or len(text)>16000:raise Problem("api.invalid")
    state=handle(db,"state",{"provider":key,"bot":agent})
    check=data.get("checkOnly") in ("1",True)
    if not check and state["phase"]!="ready":raise Problem(offline)
    if "binding" in data and data["binding"]!=state.get("binding"):raise Problem("api.connection_changed")
    if issue_id and not assistant and not check and db.execute(
        "SELECT 1 FROM member_chat_layout WHERE company=? AND agent=? AND issue=? AND archived>0",
        (*folder_scope,issue_id)).fetchone():raise Problem("api.restore")
    request,retry,known=reserve(db,data.get("requestId"),"comment" if issue_id else "direct",
                                company,author,agent,text,issue_id,state.get("binding"),check=check)
    if check and not issue_id and not known:
        # A native create with an idempotency key is still a write if POST never
        # reached the board. A title or description match is not a receipt.
        raise Problem("api.member_unconfirmed")
    if issue_id:
        if check or known:
            matches=[row for row in call(path+"/comments?order=asc")
                     if (row.get("id")==known if known else not assistant and row.get("clientRequestId")==request)]
            if len(matches)!=1:raise Problem("api.member_unconfirmed")
            result=matches[0]
        else:
            body=dict(body=text,reopen=issue["status"] in ("done","cancelled"))
            if assistant:
                # Paperclip only deduplicates board comments by clientRequestId.
                if retry:raise Problem("api.member_unconfirmed")
            else:body["clientRequestId"]=request
            result=call(path+"/comments",body)
        if (not isinstance(result,dict) or result.get("companyId")!=company or result.get("issueId")!=issue_id
            or result.get("body")!=text or result.get("authorAgentId")!=author
            or not assistant and owner and result.get("authorUserId")!=owner
            or bool(result.get("authorUserId"))==assistant or result.get("deletedAt")
            or result.get("clientRequestId",request)!=request and not assistant):raise Problem("api.member_unconfirmed")
        comment=canonical(result.get("id"),"api.member_unconfirmed")
        if not check and not known:recorded(db,request,issue_id,comment)
        return dict(id=issue_id,number=issue.get("identifier"),comment=comment)
    issue=create_task(db,call,prefix,author,agent,text,request,retry,known,owner=owner)
    return dict(id=issue["id"],number=issue.get("identifier"),duplicate=bool(known))

def create_task(db,call,prefix,author,agent,text,request,retry,known,*,scope="direct",parent=None,owner=None,check=False):
    if check and not known:raise Problem("api.member_unconfirmed")
    company=prefix.split("/")[1]
    assistant=bool(author)
    title=text.splitlines()[0][:96].strip()
    # A legacy Codex wake checks this suffix before our POST can even return.
    # Preserve the brief verbatim and disambiguate only the derived title.
    if scope=="delegate" and re.search(r" · [0-9a-f]{8}$",title):title="“"+title+"”"
    fields=dict(title=title,description=text,status="todo",assigneeAgentId=agent,
                allowDuplicate=True,idempotencyKey=scope+"-"+request)
    if scope=="direct":
        # The board can persist an issue before our local receipt is recorded.
        fields["kvLabels"]={DIRECT_CHAT_LABEL:DIRECT_CHAT_VALUE}
    if parent:fields["parentId"]=parent
    issue=call("issues/"+known) if known else call(prefix+"issues",fields)
    if (not isinstance(issue,dict) or issue.get("companyId")!=company or issue.get("assigneeAgentId")!=agent
        or issue.get("createdByAgentId")!=author or bool(issue.get("createdByUserId"))==assistant
        or not assistant and owner and issue.get("createdByUserId")!=owner
        or issue.get("parentId")!=parent or issue.get("hiddenAt") or issue.get("deletedAt")
        or issue.get("description")!=text or issue.get("title")!=fields["title"]
        or not retry and issue.get("status") not in ("todo","in_progress")
        or known and issue.get("id")!=known
        or issue.get("deduplicated") and (not retry or issue.get("deduplicationReason")!="idempotency_key")):
        raise Problem("api.member_unconfirmed")
    uid=canonical(issue.get("id"),"api.member_unconfirmed")
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('occurrences','jobs')")}
    if (("occurrences" in tables and db.execute("SELECT 1 FROM occurrences WHERE issue=?",(uid,)).fetchone())
        or ("jobs" in tables and db.execute("SELECT 1 FROM jobs WHERE issue=? AND coalesce(origin,'web')!='team'",(uid,)).fetchone())):
        raise Problem("api.member_unconfirmed")
    if not known:recorded(db,request,uid,uid)
    return issue

def for_assistant(db,action,args):
    """Direct work only. Pairing and routine secrets stay on the owner UI."""
    name,_,op=action.partition("_")
    key={"dots":"dot","grok":"grok"}.get(name)
    if not key or op not in ("list","send","read"):raise Problem("api.invalid")
    if not allowed():
        if op=="list":return {"phase":"local"}
        raise Problem("api.paperclip_url")
    data={**args,"provider":key}
    # The personal stdio tool has no authenticated inbound request reference.
    # A model-provided UUID is not proof of an earlier owner action.
    data.pop("requestId",None)
    if op=="send" and data.get("checkOnly") in ("1",True):raise Problem("api.member_unconfirmed")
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
        assistant_identity()
        info=handle(db,"state",data)
        if info["phase"] in ("new","local","disabled","approval","pairing"):return info
        return {**info,**direct_tasks(db,"list",data,True)}
    if op=="read":return direct_tasks(db,"read",data,True)
    import delivery
    target=delivery.reply_address(db)
    sent=direct_tasks(db,"send",data,True)
    notify=bool(target and not sent.get("duplicate") and data.get("checkOnly") not in ("1",True))
    if notify:
        db.execute("INSERT OR REPLACE INTO dot_delivery(issue,after_id,target,bot) VALUES(?,?,?,?)",
                   (sent["id"],sent.get("comment") or "",target,data.get("bot") if key=="grok" else ""))
    return {**sent,"notify":notify}

def delivery_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS member_revocations(
        agent TEXT PRIMARY KEY, company TEXT NOT NULL, binding TEXT NOT NULL, grant_ref TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS member_requests(
        request TEXT PRIMARY KEY, signature TEXT NOT NULL, scope TEXT NOT NULL,
        issue TEXT, receipt TEXT UNIQUE, parent TEXT, target TEXT)""")
    db.execute("CREATE TABLE IF NOT EXISTS grok_route(slot INTEGER PRIMARY KEY,agent TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS member_chat_folders(
        company TEXT NOT NULL, agent TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(company,agent,name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS member_chat_layout(
        company TEXT NOT NULL, agent TEXT NOT NULL, issue TEXT NOT NULL,
        folder TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(company,agent,issue))""")
    db.execute("CREATE TABLE IF NOT EXISTS dot_delivery(issue TEXT PRIMARY KEY, after_id TEXT, target TEXT, bot TEXT DEFAULT '')")
    if not any(row[1]=="bot" for row in db.execute("PRAGMA table_info(dot_delivery)")):
        db.execute("ALTER TABLE dot_delivery ADD COLUMN bot TEXT DEFAULT ''")

def deliver_ready(db):
    import studio, delivery
    delivery.schema(db)
    # Old subscriptions may only have the general notification destination.
    # Without an authenticated reply route, leave them undelivered.
    route=delivery.reply_address(db)
    subscriptions=db.execute("SELECT issue,after_id,target,bot FROM dot_delivery WHERE target=?",(route,)).fetchall() if route else ()
    for uid,after,target,bot in subscriptions:
        try:
            item=direct_tasks(db,"read",{"id":uid,"terminal_only":True,"provider":"grok" if bot else "dot","bot":bot},True)
            state=item["status"]
            if state not in ("done","blocked","cancelled"):continue
            answer=""
            if state!="cancelled":
                messages=item["messages"]
                start=next((i for i,m in enumerate(messages) if m.get("id")==after),None) if after else 0
                if start is None or any(m["mine"] for m in messages[start+1:]):continue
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


