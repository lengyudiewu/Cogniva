"""Supervise the native Hermes gateway. Runs only inside the bundled Hermes image."""
import json, os, signal, subprocess, time, threading, sys
from urllib.error import URLError, HTTPError
from pathlib import Path
from locker import read, write, vault, desktop_key, workbench_key, chat_routes

home=Path("/opt/data")
cli="/opt/hermes/.venv/bin/hermes"
user=10000
proc=None
revision=None
stopping=False
runtime_env={}

def status(stage,progress,**extra):
    write("status.json",dict(stage=stage,progress=progress,rev=revision,**extra))

def stopped(signum,frame):
    global stopping
    stopping=True

def halt():
    global proc,runtime_env
    runtime_env={}
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=12)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    proc=None

def owned(path):
    os.chown(path,user,user)
    return path

def store(name,text,folder=None):
    folder=folder or home
    tmp=folder/(name+"."+os.urandom(8).hex()+".new")
    with tmp.open("x",encoding="utf8") as f:
        f.write(text)
        os.fchown(f.fileno(),user,user)
    tmp.replace(folder/name)

def child(args,env):
    return subprocess.Popen(args,env=env,cwd="/opt/hermes",user=user,group=user,extra_groups=[],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

def install(env):
    status("准备助手目录",12)
    owned(home)
    plugins=home/"plugins"
    if plugins.is_symlink():
        raise RuntimeError("plugins")
    plugins.mkdir(exist_ok=True)
    owned(plugins)
    for i,name in enumerate(("weixin","feishu")):
        status("安装官方通道组件",35+i*15)
        subprocess.run(["/bin/cp","-R","/bundle/plugins/"+name,str(plugins)],user=user,group=user,
                       extra_groups=[],check=True,stderr=subprocess.DEVNULL)
    status("检查 Hermes 运行环境",76)
    check=child([cli,"--version"],env)
    try:
        if check.wait(timeout=50):
            raise RuntimeError("version")
    finally:
        if check.poll() is None:
            check.kill()
    store(".cogniva-installed","v1.1.0")
    status("正在加载模型列表",82)

catalog={}
model_env={}
option_cache={}
model_worker=None

def hermes_helper(req,env,timeout=50):
    result=subprocess.run([sys.executable,"-B","/bundle/hermes_models.py"],env=env,cwd="/opt/hermes",
        input=json.dumps(req).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        user=user,group=user,extra_groups=[],check=True,timeout=timeout)
    return json.loads(result.stdout)

def model_job(req):
    nonce=req["nonce"]
    provider=req["provider"]
    def reply(**data):
        write("model-result.json",dict(nonce=nonce,provider=provider,**data))
    try:
        item=catalog[provider]
        if req["action"]=="verify":
            key=vault(req["ref"],role="runner") if item["mode"]=="key" else None
            result=hermes_helper(dict(action="verify",provider=provider,model=req["model"],key=key),model_env)
            reply(**result)
        elif req["action"]=="device" and item["mode"]=="device":
            import selectors
            with subprocess.Popen([sys.executable,"-B","/bundle/hermes_models.py"],cwd="/opt/hermes",
                    env=model_env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                    user=user,group=user,extra_groups=[]) as child_proc, selectors.DefaultSelector() as sel:
                try:
                    child_proc.stdin.write(json.dumps(req).encode())
                    child_proc.stdin.close()
                    sel.register(child_proc.stdout,selectors.EVENT_READ)
                    deadline=time.monotonic()+930
                    while not stopping and time.monotonic()<deadline and read("model-cancel.json")!=nonce:
                        if not sel.select(0.5):continue
                        line=child_proc.stdout.readline()
                        if not line:break
                        data=json.loads(line)
                        reply(**data)
                        if data["state"]!="pending":return
                finally:
                    if child_proc.poll() is None:child_proc.kill()
            reply(state="expired")
    except Exception:
        reply(state="failed",ok=False)

def model_requests():
    global model_worker
    if model_worker and model_worker.is_alive():return
    req=read("model-req.json")
    if not req:return
    write("model-req.json",None)
    if req.get("until",0)<time.time():return
    model_worker=threading.Thread(target=model_job,args=(req,),daemon=True)
    model_worker.start()

def desktop_tools():
    store(".desktop-access",desktop_key())
    return {"cogniva":{"command":sys.executable,"args":["-B","/bundle/codex_tools.py"]}}

def model_routes(options,cfg,env,secret):
    # Hermes resolves each key_env separately. Never redirect the primary provider's credentials.
    for role,m in cfg.get("routes",{}).items():
        if role=="workbench":continue
        entry={"provider":m.get("native") or "custom","model":m["id"]}
        if m.get("url"):entry.update(base_url=m["url"],api_mode="chat_completions")
        if m.get("ref"):
            name="COGNIVA_MODEL_"+role.upper()+"_KEY"
            env[name]=secret(m["ref"])
            entry["key_env"]=name
        if role=="fallback":options["fallback_providers"]=[entry]
        else:options.setdefault("auxiliary",{})[role]=entry

def home_channels(options,cfg,env):
    for k in ("weixin","telegram","feishu"):
        name=k.upper()+"_HOME_CHANNEL"
        # Explicitly clear a previously set home and topic, even after disconnect.
        env[name]=env[name+"_THREAD_ID"]=""
        if k not in cfg.get("channels",{}) or not cfg.get("homes",{}).get(k):continue
        owner=env[k.upper()+"_ALLOWED_USERS"]
        if k=="feishu" and not owner.startswith("ou_"):raise ValueError("Feishu open ID required")
        env[name]=owner
        target=dict(platform=k,chat_id=owner,user_id=owner,name=cfg["channels"][k])
        options.setdefault("platforms",{}).setdefault(k,{})["home_channel"]=target

def configure_profiles(options,cfg,env,secret):
    # Native Hermes multiplexing uses a separate home and API key per profile.
    folder=home/"profiles"/"workbench"
    for path in (folder.parent,folder):
        if path.is_symlink():raise RuntimeError("profile path")
        path.mkdir(mode=0o700,exist_ok=True)
        owned(path)
    routes={}
    for alias,m in chat_routes(cfg).items():
        route={"model":m["id"],"provider":m.get("native") or "custom"}
        if m.get("url"):route["base_url"]=m["url"]
        if m.get("ref"):
            key="COGNIVA_CHAT_"+alias[3:].upper()
            env[key]=secret(m["ref"])
            route["api_key"]="${"+key+"}"
        routes[alias]=route
    options["gateway"]={"multiplex_profiles":True}
    options.setdefault("platforms",{})["api_server"]={"enabled":True,"extra":{"model_routes":routes,"direct_model_requests":True}}
    work=cfg.get("routes",{}).get("workbench") or cfg["model"]
    model={"default":work["id"],"provider":work.get("native") or "custom"}
    if work.get("url"):model.update(base_url=work["url"],api_mode="chat_completions")
    profile={k:options[k] for k in ("_config_version","agent","timezone","display")}
    profile["model"]=model
    profile["platforms"]={"api_server":options["platforms"]["api_server"]}
    store("config.yaml",json.dumps(profile,ensure_ascii=False),folder)
    store("SOUL.md","Your name is "+(cfg.get("workName") or "Cogniva")+". You are the Cogniva workspace assistant. Help with the current page, configuration and navigation. Use only observed state.\n",folder)
    store(".env","API_SERVER_KEY="+workbench_key()+"\n",folder)

def apply(cfg):
    global proc,runtime_env,catalog,model_env
    env={**os.environ,"HOME":str(home),"HERMES_HOME":str(home),"PYTHONUNBUFFERED":"1",
         "UV_OFFLINE":"1","PIP_NO_INDEX":"1","HERMES_DISABLE_LAZY_INSTALLS":"1","HERMES_NO_UPDATE_CHECK":"1",
         "TZ":cfg.get("zone") or "UTC","LITELLM_LOCAL_MODEL_COST_MAP":"True"}
    if not (home/".cogniva-installed").exists():
        install(env)
    model_env=env.copy()
    if not catalog:
        try:
            catalog=hermes_helper({"action":"catalog"},model_env)
            write("catalog.json",{k:{f:v[f] for f in ("label","mode","models")} for k,v in catalog.items()})
        except Exception:
            write("catalog.json",{})
    if not cfg.get("model"):
        status("安装完成",100,installed=True)
        return
    status("正在启动助手",88,installed=True)
    model=cfg["model"]
    provider=model.get("native") or "custom"
    groups={}
    for alias,m in chat_routes(cfg).items():
        groups.setdefault(m.get("native") or "custom",[]).append(m["id"])
    groups[provider].extend(catalog.get(provider,{}).get("models",[]))
    signature=tuple((k,tuple(dict.fromkeys(v))) for k,v in groups.items())
    if signature not in option_cache:
        option_cache.clear()
        try:
            option_cache[signature]=hermes_helper(dict(action="group_options",groups=dict(signature)),model_env,timeout=16)
        except Exception:
            pass
    caps=option_cache.get(signature,{})
    choices=caps.get(provider,{}).copy()
    for alias,m in chat_routes(cfg).items():
        choices[alias]=caps.get(m.get("native") or "custom",{}).get(m["id"],{})
    write("chat-options.json",dict(provider=provider,choices=choices))
    def secret(key):
        return vault(key,role="runner")
    env.update(API_SERVER_KEY=read("internal.json"),API_SERVER_HOST="0.0.0.0",API_SERVER_PORT="8642")
    if model.get("native"):
        slug=model["native"]
        native=catalog[slug]
        if native["mode"]=="key":env[native["key_env"]]=secret(model["ref"])
        model_cfg={"default":model["id"],"provider":slug}
    else:
        env.update(OPENAI_API_KEY=secret(model["ref"]),OPENAI_BASE_URL=model["url"])
        model_cfg={"default":model["id"],"provider":"custom","base_url":model["url"],"api_mode":"chat_completions"}
    channels=cfg.get("channels",{})
    if "weixin" in channels:
        wx=secret("weixin")
        env.update(WEIXIN_ACCOUNT_ID=wx["account"],WEIXIN_TOKEN=wx["token"],WEIXIN_BASE_URL=wx["base"],
            WEIXIN_ALLOWED_USERS=wx["user"],WEIXIN_DM_POLICY="allowlist",WEIXIN_GROUP_POLICY="disabled")
    if "feishu" in channels:
        fs=secret("feishu")
        env.update(FEISHU_APP_ID=fs["app"],FEISHU_APP_SECRET=fs["token"],FEISHU_ALLOWED_USERS=fs["user"],
                   FEISHU_CONNECTION_MODE="websocket")
    if "telegram" in channels:
        tg=secret("telegram")
        env.update(TELEGRAM_BOT_TOKEN=tg["token"],TELEGRAM_ALLOWED_USERS=tg["user"])
    persona=cfg["profile"]
    store("SOUL.md","你的名字是"+persona["name"]+"。\n"+
          ("称呼用户为"+persona["call"]+"。\n" if persona["call"] else "")+persona["style"]+"\n")
    options={"_config_version":61,"mcp_servers":desktop_tools(),"model":model_cfg,
             "agent":{"max_turns":12},"timezone":env["TZ"],"display":{"show_reasoning":False},
             "plugins":{"enabled":["weixin","feishu","telegram"]}}
    model_routes(options,cfg,env,secret)
    if os.getenv("TEST_TELEGRAM"):
        options["platforms"]={"telegram":{"extra":{"base_url":os.environ["TEST_TELEGRAM"]}}}
    if (home/".env").is_file():
        inherited=hermes_helper(dict(action="homes",homes=cfg.get("homes",{})),env)
        for k in inherited:cfg.setdefault("homes",{}).setdefault(k,True)
    home_channels(options,cfg,env)
    configure_profiles(options,cfg,env,secret)
    store("config.yaml",json.dumps(options,ensure_ascii=False))
    runtime_env=env
    proc=child([cli,"gateway","run","--replace"],env)
    status("等待网关就绪",96,installed=True,homes=cfg.get("homes",{}))

def send_original(cfg):
    # Claim each explicit request once. Never retry an ambiguous delivery.
    pending=read("out.json")
    if not pending:
        return
    write("out.json",None)
    key=pending["channel"]
    ok=inactive=False
    if proc and key in cfg.get("channels",{}) and pending["rev"]==revision:
        try:
            account=vault(key,role="runner")
            cmd=([sys.executable,"-B","/bundle/weixin_send.py"] if key=="weixin" else
                 [cli,"send","--to",key+":"+account["user"],"--file","-","--json"])
            if key=="weixin" and pending.get("test"):cmd.append("--test")
            result=subprocess.run(cmd,
                env=runtime_env,input=pending["body"].encode(),stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,user=user,group=user,extra_groups=[],timeout=40,cwd="/opt/hermes")
            reply=json.loads(result.stdout)
            ok=result.returncode==0 and reply.get("success") is True and not reply.get("skipped")
            inactive=reply.get("inactive") is True
        except Exception:
            pass
    write("sent.json",{"nonce":pending["nonce"],"ok":ok,"inactive":inactive})

def supervise():
    global revision
    signal.signal(signal.SIGTERM,stopped)
    signal.signal(signal.SIGINT,stopped)
    os.umask(0o077)
    retry_at=0
    while not stopping:
        cfg=read("job.json",{})
        if cfg.get("rev")!=revision or (retry_at and time.monotonic()>=retry_at):
            retry_at=0
            halt()
            revision=cfg.get("rev")
            try:
                if cfg.get("active"):
                    apply(cfg)
                else:
                    status("已停用",0)
            except (URLError,ConnectionError,TimeoutError) as exc:
                if isinstance(exc,HTTPError) and exc.code<500:
                    status("凭证不可用，请检查配置",0,failed=True)
                else:
                    status("等待凭证服务",35)
                    retry_at=time.monotonic()+5
            except Exception as exc:
                status("启动失败，请重试",0,failed=True,reason=type(exc).__name__)
        if proc and proc.poll() is not None:
            status("网关未能启动，请检查配置",0,failed=True)
            halt()
        if cfg.get("active"):model_requests()
        send_original(cfg)
        time.sleep(.12 if cfg.get("active") and not proc else .4)
    halt()

if __name__=="__main__":
    supervise()
