"""Idempotent setup within the existing short-lived Paperclip owner session."""
from locker import vault,team_key,write
from team import ROLES, catalog

def checkpoint(bucket,key,save,fn):
    """For non-idempotent native writes an absent response is not a failed write."""
    if key in bucket:return bucket[key]
    if bucket.get("unconfirmed"):
        raise RuntimeError("核对 Paperclip 中未确认的初始化操作后再继续："+bucket["unconfirmed"])
    bucket["unconfirmed"]=key
    save()
    result=fn()
    bucket[key]=result
    del bucket["unconfirmed"]
    save()
    return result

def setup(call,state,save):
    company=state["company"]
    cp="companies/"+company+"/"
    t=state.setdefault("team",{})
    def once(key,fn):return checkpoint(t,key,save,fn)
    def secret(role):
        return once("secret-"+role,lambda:call(cp+"secrets",{
            "name":"cv-team-"+role,"value":team_key(role)})["id"])
    def hermes():
        return call(cp+"agents",dict(name="Hermes",role="general",adapterType="hermes_gateway",
            adapterConfig=dict(apiBaseUrl="https://team-tls",apiKey=dict(type="secret_ref",
                secretId=secret("runs"),version="latest"),sessionKeyStrategy="issue"),
            runtimeConfig={"heartbeat":dict(enabled=False,wakeOnAssignment=True,
                                  wakeOnDemand=True,wakeOnMention=False,maxConcurrentRuns=1)}))["id"]
    if "hermes" not in t:secret("runs")
    h=once("hermes",hermes)
    def identity():
        key=call("agents/"+h+"/keys",{"name":"Cogniva Hermes"})
        vault("paperclip-hermes",dict(company=company,agent=h,token=key["token"]))
        return key["id"]
    once("hermes-key",identity)
    for role in ROLES:
        name="Cogniva "+role
        def connection():
            ref=dict(name="team",secretId=secret(role),placement="header",key="Authorization",prefix="Bearer ")
            return call(cp+"tools/connections",dict(applicationName=name,name=name,transport="mcp_remote",
                 authKind="api_key",credentialRefs=[ref],enabled=True,status="draft",
                 credentialSecretRefs=[dict(configPath="team",secretId=ref["secretId"],required=True)],
                 config={"url":"http://web:8080/internal/team/"+role}))["id"]
        if "connection-"+role not in t:secret(role)
        cid=once("connection-"+role,connection)
        new_profile="profile-"+role not in t
        if new_profile and not t.get("unconfirmed"):
            entries=call("tool-connections/"+cid+"/catalog/refresh",{})["catalog"]
            expected={tool["name"] for tool in catalog(role)}
            ids=[e["id"] for e in entries if e["entryKind"]=="tool" and e["name"] in expected]
            if len(set(ids))!=len(expected) or {e["name"] for e in entries if e["id"] in ids}!=expected:raise RuntimeError("Incomplete tool catalog")
            # Active connections may default to company access. Finish the draft explicitly.
            agents=[h] if role=="hermes" else [state["agent"]] if role=="codex" else []
        def activate():
            # Existing runners do not imply consent to a managed tool grant.
            result=call(cp+"tools/apps/"+cid+"/finish",dict(access=dict(agentIds=agents),enabledCatalogEntryIds=ids))
            if result["profile"]["defaultAction"]!="deny":raise RuntimeError("Unexpected tool grants")
            return result["profile"]["id"]
        pid=once("profile-"+role,activate)
        # An older checklist cannot distinguish a removed grant from a missing
        # feature. Refresh discoverable schemas, never add profile entries.
        if "learning-citations-"+role not in t:
            if not new_profile:
                current=call("tool-connections/"+cid+"/catalog/refresh",{})["catalog"]
                if not {"experience_apply","knowledge_share"}<={e["name"] for e in current if e["entryKind"]=="tool"}:
                    raise RuntimeError("Incomplete learning catalog")
            t["learning-citations-"+role]=True
            save()
        if new_profile:
            t["learning-v1-"+role]=t["notebook-v1-"+role]="fresh"
            save()
        def gateway():
            g=call(cp+"tools/gateways",dict(name=name,profileId=pid))
            return dict(id=g["id"],path=g["endpointPath"],profile=pid)
        g=once("gateway-"+role,gateway)
        def issue():
            k=call("tool-gateway/gateways/"+g["id"]+"/tokens",dict(name=name,clientLabel=role,companyId=company))
            vault("gateway-"+role,dict(**g,token=k["token"],tokenId=k["id"]))
            return k["id"]
        once("token-"+role,issue)
    write("team.json",dict(company=company,owner=state.get("ownerId"),codex=state.get("agent"),hermes=h,
                            profiles={role:t["profile-"+role] for role in ROLES}))
    return t
