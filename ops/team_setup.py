"""Idempotent setup within the existing short-lived Paperclip owner session."""
from locker import vault,team_key,write
from team import ROLES, catalog

def setup(call,state,save):
    company=state["company"]
    cp="companies/"+company+"/"
    t=state.setdefault("team",{})
    def once(key,fn):
        if key not in t:
            t[key]=fn()
            save()
        return t[key]
    def secret(role):
        return once("secret-"+role,lambda:call(cp+"secrets",{
            "name":"cv-team-"+role,"value":team_key(role)})["id"])
    def hermes():
        return call(cp+"agents",dict(name="Hermes",role="general",adapterType="hermes_gateway",
            adapterConfig=dict(apiBaseUrl="https://team-tls",apiKey=dict(type="secret_ref",
                secretId=secret("runs"),version="latest"),sessionKeyStrategy="issue"),
            runtimeConfig={"heartbeat":dict(enabled=False,wakeOnAssignment=True,
                                  wakeOnDemand=True,wakeOnMention=False,maxConcurrentRuns=1)}))["id"]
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
        cid=once("connection-"+role,connection)
        def activate():
            entries=call("tool-connections/"+cid+"/catalog/refresh",{})["catalog"]
            expected={tool["name"] for tool in catalog(role)}
            ids=[e["id"] for e in entries if e["entryKind"]=="tool" and e["name"] in expected]
            if len(ids)!=len(expected):raise RuntimeError("Incomplete tool catalog")
            # Active connections may default to company access. Finish the draft explicitly.
            agents=[h] if role=="hermes" else [state["agent"]] if role=="codex" else []
            if role in ("dot","grok"):
                # An installation upgraded in place may already have connected runners.
                import sqlite3
                db=sqlite3.connect("file:/state/space.db?mode=ro",uri=True)
                try:
                    for kind,agent in db.execute("SELECT kind,agent FROM external_members"):
                        if kind.split(":")[0]!=role:continue
                        info=call(cp+"agents/"+agent+"/"+role+"-binding")
                        if (info.get("binding") or {}).get("connected"):agents.append(agent)
                finally:db.close()
            result=call(cp+"tools/apps/"+cid+"/finish",dict(access=dict(agentIds=agents),enabledCatalogEntryIds=ids))
            if result["profile"]["defaultAction"]!="deny":raise RuntimeError("Unexpected tool grants")
            return result["profile"]["id"]
        new_profile="profile-"+role not in t
        pid=once("profile-"+role,activate)
        # Roll out only the built-in additions on untouched deny-by-default
        # profiles. Never replace user bindings, revive removed grants or
        # authorize arbitrary tools returned by a catalog refresh.
        def extend():
            if new_profile:return "fresh"
            profile=next(p for p in call(cp+"tools/profiles")["profiles"] if p["id"]==pid)
            entries=profile["entries"]
            if (profile["defaultAction"]!="deny" or not entries or
                profile.get("metadata",{}).get("connectionId")!=cid or
                any(e["connectionId"]!=cid or e["effect"]!="include" or e.get("conditions")
                    or e["selectorType"]!="catalog_entry" for e in entries)):
                return "custom"
            found=call("tool-connections/"+cid+"/catalog/refresh",{})["catalog"]
            available={e["name"]:e["id"] for e in found if e["entryKind"]=="tool"}
            additions={"experience_apply","task_outcome","learning_read","learning_find"}
            if "notebook-v1-"+role not in t:additions.update({"notebook_list","notebook_read","notebook_save"})
            if "perspective-v1-"+role not in t:additions.add("profile_note")
            if "knowledge-v1-"+role not in t:
                additions.update({"knowledge_find","knowledge_read","knowledge_share","model_access","model_consult"})
            shipped={tool["name"] for tool in catalog(role)}
            if not shipped<=available.keys():raise RuntimeError("Incomplete tool catalog")
            enabled={e["catalogEntryId"] for e in entries}
            if not {available[k] for k in shipped-additions}<=enabled<={available[k] for k in shipped}:
                return "custom"
            for name2 in sorted(additions):
                if available[name2] not in enabled:
                    call("tool-profiles/"+pid+"/entries",dict(selectorType="catalog_entry",effect="include",
                         applicationId=entries[0]["applicationId"],connectionId=cid,catalogEntryId=available[name2]))
            return "extended"
        # Existing gateways need the new optional citation fields, no new grants.
        def refresh_citations():
            if not new_profile and "learning-v1-"+role in t:
                current=call("tool-connections/"+cid+"/catalog/refresh",{})["catalog"]
                if not {"experience_apply","knowledge_share"}<={e["name"] for e in current if e["entryKind"]=="tool"}:
                    raise RuntimeError("Incomplete learning catalog")
            return True
        once("learning-citations-"+role,refresh_citations)
        once("learning-v1-"+role,extend)
        once("notebook-v1-"+role,lambda:t["learning-v1-"+role])
        def gateway():
            g=call(cp+"tools/gateways",dict(name=name,profileId=pid))
            return dict(id=g["id"],path=g["endpointPath"],profile=pid)
        g=once("gateway-"+role,gateway)
        def issue():
            k=call("tool-gateway/gateways/"+g["id"]+"/tokens",dict(name=name,clientLabel=role,companyId=company))
            vault("gateway-"+role,dict(**g,token=k["token"],tokenId=k["id"]))
            return k["id"]
        once("token-"+role,issue)
    write("team.json",dict(hermes=h,profiles={role:t["profile-"+role] for role in ROLES}))
    return t
