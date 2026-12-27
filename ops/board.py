"""One-time Paperclip provisioning in the private setup container."""
import http.cookiejar, json, os, secrets, time
from pathlib import Path
from urllib.request import Request, build_opener, HTTPCookieProcessor, ProxyHandler
from urllib.error import HTTPError
from locker import vault

base="http://paperclip:3100"
jar=http.cookiejar.CookieJar(policy=http.cookiejar.DefaultCookiePolicy(secure_protocols=("https","http")))
session=build_opener(ProxyHandler({}),HTTPCookieProcessor(jar))

def call(path,data=None):
    req=Request(base+"/api/"+path,None if data is None else json.dumps(data).encode(),
                {"Content-Type":"application/json","Origin":base})
    with session.open(req,timeout=12) as f:return json.load(f)

def setup():
    os.umask(0o077)
    file=Path("/recovery/board.json")
    def save():
        tmp=file.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(file)
    if file.exists():
        state=json.loads(file.read_text())
    else:
        state={"email":"cogniva-"+secrets.token_hex(8)+"@owner.invalid","password":secrets.token_urlsafe(36)}
        save()
    import cloud
    import team_setup
    auth={k:state[k] for k in ("email","password")}
    try:call("auth/sign-in/email",auth)
    except HTTPError as e:
        if e.code not in (401,403):raise
        call("auth/sign-up/email",dict(auth,name="Cogniva"))
    if state.get("ready"):
        team_setup.setup(call,state,save)
        cloud.operator_session(jar,state["company"])
        return
    if not state.get("owner"):
        if not call("bootstrap/claim",{}).get("claimed"):raise SystemExit("Paperclip 已有其他所有者。")
        state["owner"]=True
        save()
    if not state.get("company"):
        state["company"]=call("companies",{"name":"Cogniva"})["id"]
        save()
    if not state.get("agent"):
        heartbeat=dict(enabled=False,wakeOnAssignment=True,wakeOnDemand=True,wakeOnMention=False,maxConcurrentRuns=1)
        state["agent"]=call("companies/"+state["company"]+"/agents",{
          "name":"Codex","role":"engineer","adapterType":"http","adapterConfig":{"url":"http://web:8080/api/desktop/wake","timeoutMs":3600000},
          "runtimeConfig":{"heartbeat":heartbeat}})["id"]
        save()
    for _ in range(40):
        if call("agents/"+state["agent"])["lifecycleState"]=="ready":break
        time.sleep(1)
    else:raise SystemExit("Paperclip 尚未确认本地成员适配器。")
    key=call("agents/"+state["agent"]+"/keys",{"name":"Cogniva desktop"})
    vault("paperclip-codex",{"company":state["company"],"agent":state["agent"],"token":key["token"]})
    cloud.operator_session(jar,state["company"])
    state["ready"]=True
    save()
    team_setup.setup(call,state,save)

if __name__=="__main__":
    try:setup()
    except HTTPError as e:
        raise SystemExit("Paperclip 接入失败 "+e.url.split("/")[-1]+" HTTP "+str(e.code)) from None

