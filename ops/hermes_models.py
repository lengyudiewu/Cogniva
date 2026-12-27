"""Hermes v1.1 adapter. Runs as the gateway user with the bundled Hermes interpreter."""
import asyncio
import contextlib
import json
import os
import sys
import time
import tempfile

def catalog():
    from hermes_cli.provider_catalog import provider_catalog
    from hermes_cli.models import static_catalog
    from hermes_cli.models_catalog_static import OPENROUTER_MODELS
    from hermes_cli.web_routers import oauth
    devices={p["id"] for p in oauth._build_oauth_catalog() if p.get("flow")=="device_code"}
    result={}
    for p in provider_catalog():
        if p.slug=="custom":continue
        mode="external"
        if p.slug in devices:mode="device"
        elif p.auth_type=="api_key" and p.api_key_env_vars:mode="key"
        models=static_catalog(p.slug)
        if p.slug=="openrouter" and not models:models=[m for m,_ in OPENROUTER_MODELS]
        result[p.slug]=dict(label=p.label,mode=mode,models=models,key_env=p.api_key_env_vars[0] if mode=="key" else "")
    return result

def options(provider,models):
    # Use the capability inventory and /reasoning choices shipped with this Hermes.
    from hermes_cli.inventory import _apply_capabilities
    from agent.reasoning_effort import offered_effort_levels
    row={"slug":provider,"models":models}
    _apply_capabilities([row])
    result={}
    for name,cap in row.get("capabilities",{}).items():
        tiers=["priority"] if cap.get("fast") else []
        if cap.get("ultrafast"):tiers.append("ultrafast")
        efforts=list(offered_effort_levels(provider,name)) if cap.get("reasoning") else []
        if cap.get("can_disable_reasoning") is False:efforts=[v for v in efforts if v!="none"]
        result[name]={"efforts":efforts,"tiers":tiers}
    return result

def apply_key(provider,key,env):
    from hermes_cli.provider_catalog import provider_catalog_by_slug
    p=provider_catalog_by_slug()[provider]
    if key:
        if p.auth_type!="api_key":raise ValueError()
        env[p.api_key_env_vars[0]]=key

def verify(p,model,key):
    from hermes_cli.runtime_provider import resolve_runtime_provider
    from agent.auxiliary_client import _get_cached_client
    apply_key(p,key,os.environ)
    runtime=resolve_runtime_provider(requested=p,target_model=model)
    if runtime.get("provider")!=p or (key and runtime.get("api_key")!=key):
        raise ValueError()
    client,selected=_get_cached_client(p,model,main_runtime=runtime)
    if not client or not selected:raise ValueError()
    result=client.chat.completions.create(model=selected,messages=[{"role":"user","content":"只回复 OK"}],
                                         max_tokens=96,timeout=35)
    if not result.choices[0].message.content:raise ValueError()
    return {"ok":True}

def reconcile_homes(request):
    # /sethome mirrors targets to .env. Preserve an existing owner's DM on upgrade.
    from dotenv import dotenv_values
    from hermes_cli.config import get_env_path,remove_env_value
    saved=dotenv_values(get_env_path(),interpolate=False)
    inherited=[]
    for k in ("weixin","telegram","feishu"):
        name=k.upper()+"_HOME_CHANNEL"
        owner=os.environ.get(k.upper()+"_ALLOWED_USERS")
        if owner and saved.get(name)==owner and request.get(k,True):
            inherited.append(k)
        elif name in saved:
            remove_env_value(name,only_if_stored=True)
        if name+"_THREAD_ID" in saved:remove_env_value(name+"_THREAD_ID",only_if_stored=True)
    return inherited

async def device(p,send):
    from hermes_cli.web_routers import oauth
    info=await oauth._start_device_code_flow(p)
    url=info["verification_url"]
    if not url.startswith("https://"):raise ValueError()
    send(dict(state="pending",url=url,code=info["user_code"],expires=info["expires_in"]))
    until=time.monotonic()+min(int(info["expires_in"]),900)
    while time.monotonic()<until:
        status=(await oauth.poll_oauth_session(p,info["session_id"]))["status"]
        if status!="pending":
            return {"state":"approved" if status=="approved" else "failed"}
        await asyncio.sleep(1)
    return {"state":"expired"}

if __name__=="__main__":
    output=sys.stdout
    def send(data):
        print(json.dumps(data),file=output,flush=True)
    with contextlib.redirect_stdout(sys.stderr):
        req=json.load(sys.stdin)
        action=req["action"]
        if action=="catalog":send(catalog())
        elif action=="group_options":send({p:options(p,names) for p,names in req["groups"].items()})
        elif action=="options":send(options(req["provider"],req["models"]))
        elif action=="verify":
            # Keep key validation separate from the active Hermes credential pool.
            with tempfile.TemporaryDirectory() as temp:
                if req.get("key"):
                    os.environ.update(HERMES_HOME=temp,HOME=temp)
                send(verify(req["provider"],req["model"],req.get("key")))
        elif action=="homes":send(reconcile_homes(req["homes"]))
        elif action=="device":send(asyncio.run(device(req["provider"],send)))

