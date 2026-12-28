"""One-time Paperclip provisioning in the private setup container."""
import http.cookiejar, json, os, secrets, time, sys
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

def setup(*,refresh=False):
    os.umask(0o077)
    file=Path("/recovery/board.json")
    def save():
        tmp=file.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(file)
    fresh=not file.exists()
    if refresh and fresh:raise SystemExit("没有已有的 Paperclip 安装记录。")
    if not fresh:
        state=json.loads(file.read_text())
    else:
        state={"registration":"new","email":"cogniva-"+secrets.token_hex(8)+"@owner.invalid","password":secrets.token_urlsafe(36)}
        save()
    import cloud
    import team_setup
    if refresh and not state.get("ready"):raise SystemExit("请先完成 Paperclip 初始化。")
    auth={k:state[k] for k in ("email","password")}
    try:login=call("auth/sign-in/email",auth)
    except HTTPError as e:
        if (refresh or state.get("registration")!="new" or e.code not in (401,403)
            or any(state.get(k) for k in ("ownerId","owner","company","agent","ready"))):raise
        # A failed initial sign-in can be retried. Once signup was dispatched
        # only sign-in can prove that the original identity exists.
        state["registration"]="attempted"
        save()
        login=call("auth/sign-up/email",dict(auth,name="Cogniva"))
    if state.pop("registration",None):save()
    principal=(login.get("user") or {}).get("id")
    if state.get("ownerId") and state["ownerId"]!=principal:raise SystemExit("Paperclip 所有者身份不一致。")
    if principal and not state.get("ownerId") and not refresh:
        state["ownerId"]=principal
        save()
    if refresh:
        cloud.operator_session(jar,state["company"])
        return
    if state.get("ready"):
        team_setup.setup(call,state,save)
        cloud.operator_session(jar,state["company"])
        return
    def once(key,fn):return team_setup.checkpoint(state,key,save,fn)
    def claim():
        if not call("bootstrap/claim",{}).get("claimed"):raise SystemExit("Paperclip 已有其他所有者。")
        return True
    once("owner",claim)
    once("company",lambda:call("companies",{"name":"Cogniva"})["id"])
    def codex():
        heartbeat=dict(enabled=False,wakeOnAssignment=True,wakeOnDemand=True,wakeOnMention=False,maxConcurrentRuns=1)
        return call("companies/"+state["company"]+"/agents",{
          "name":"Codex","role":"engineer","adapterType":"http","adapterConfig":{"url":"http://web:8080/api/desktop/wake","timeoutMs":3600000},
          "runtimeConfig":{"heartbeat":heartbeat}})["id"]
    once("agent",codex)
    for _ in range(40):
        if call("agents/"+state["agent"])["lifecycleState"]=="ready":break
        time.sleep(1)
    else:raise SystemExit("Paperclip 尚未确认本地成员适配器。")
    def identity():
        key=call("agents/"+state["agent"]+"/keys",{"name":"Cogniva desktop"})
        vault("paperclip-codex",{"company":state["company"],"agent":state["agent"],"token":key["token"]})
        return key["id"]
    once("codex-key",identity)
    cloud.operator_session(jar,state["company"])
    state["ready"]=True
    save()
    team_setup.setup(call,state,save)

if __name__=="__main__":
    if sys.argv[1:] not in ([],["--refresh-session"]):raise SystemExit("Invalid setup option")
    try:setup(refresh=bool(sys.argv[1:]))
    except HTTPError as e:
        raise SystemExit("Paperclip 接入失败 "+e.url.split("/")[-1]+" HTTP "+str(e.code)) from None

