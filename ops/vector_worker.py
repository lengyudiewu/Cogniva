"""Offline index changes for the pinned native OpenViking container.

Only a loopback server may touch a candidate collection. The old config stays
authoritative until the new collection passes a cold read and metadata checks.
"""
import os
import re
import secrets
import signal
import subprocess
import sys
from pathlib import Path
import contextlib
from urllib.request import Request,build_opener,ProxyHandler
import json
from urllib.parse import urlencode
import time

def require(value):
    if not value:raise ValueError("index verification failed")

def request(port,key,route,data=None,*,method=None,**params):
    url="http://127.0.0.1:"+str(port)+"/api/v1/"+route+"?"+urlencode(params)
    req=Request(url,None if data is None else json.dumps(data).encode(),
                {"Content-Type":"application/json","X-API-Key":key},method=method)
    with build_opener(ProxyHandler({})).open(req,timeout=7200) as response:
        r=json.load(response)
        require(r.get("status")=="ok")
        return r

def member(port,root,role):
    users=request(port,root,"admin/accounts/cogniva/users",name=role,
                  role="admin" if role=="custodian" else "user",limit=1)["result"]
    require(len(users)==1 and users[0]["user_id"]==role and users[0]["api_key"])
    def call(*args,**kw):return request(port,users[0]["api_key"],*args,**kw)
    return call

def inventory(port,root,roles):
    result={}
    for role in roles:
        c=member(port,root,role)
        paths=["viking://resources","viking://agent"] if role=="custodian" else ["viking://user/"+role]
        items=result[role]={}
        # Native recursive ls truncates deep branches. Page each directory
        # independently, without traversing private or conversation subtrees.
        while paths:
            path=paths.pop()
            cursor=0
            while True:
                page=c("fs/ls",uri=path,output="original",recursive="false",include_tags="true",
                       limit=250,offset=cursor,sort_by="name",sort_order="asc")
                for row in page["result"]:
                    uri=row["uri"]
                    require(uri.startswith(path+"/") and uri not in items and row.get("access")!="denied")
                    child=uri[len(path)+1:]
                    require(child and "/" not in child and child not in (".",".."))
                    if child in ("sessions","privacy"):continue
                    if row["isDir"]:paths.append(uri)
                    rec={"tags":sorted(row.get("tags") or []),"size":None if row["isDir"] else row["size"]}
                    if uri.startswith("viking://resources/"):
                        acl=c("acl",uri=uri)["result"]
                        rec.update(acl_mode=acl["acl_mode"],entries=sorted(acl["direct_entries"],key=str),
                                   effective=sorted(acl["effective_entries"],key=str))
                    items[uri]=rec
                if not page.get("has_more"):break
                require(page["result"])
                cursor+=len(page["result"])
    return result

def rebuild(port,root,before,progress):
    for role,rows in before.items():
        c=member(port,root,role)
        scope="viking://" if role=="custodian" else "viking://user/"+role
        report=c("content/reindex",dict(uri=scope,mode="vectors_only",force=True,wait=True))["result"]
        progress(role,report.get('rebuilt_records'),report.get("failed_records"))
        require(report.get("failed_records")==0 and not report.get("unsupported_records"))
        for uri,item in sorted(rows.items(),key=lambda x:x[0].count('/')):
            if "acl_mode" in item and (item["acl_mode"]=="restricted" or item["entries"]):
                c("acl",dict(uri=uri,acl_mode=item["acl_mode"],entries=item["entries"]),method="PUT")
            if item["tags"]:c("fs/attrs/set_tags",dict(uri=uri,tags=item["tags"]))
    after=inventory(port,root,before)
    require(before==after)

ROLES=("custodian","owner","personal","workbench","hermes","codex","dot","grok","archive")
HOME=Path(os.getenv("OPENVIKING_CONFIG_FILE","/app/.openviking/ov.conf"))
JOBS=Path("/vectors")
LOCAL="bge-small-zh-v1.5"
PORT=1944

def write(path,obj):
    tmp=path.with_suffix(".tmp")
    with tmp.open("w") as f:
        os.fchmod(f.fileno(),0o644 if path.parent==JOBS else 0o600)
        json.dump(obj,f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)
    fd=os.open(path.parent,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)

def route(config):
    dense=config["embedding"]["dense"]
    return "local" if dense.get("api_base")=="http://indexer:8080/v1" and dense["model"]==LOCAL else dense["model"]

def candidate(config,job):
    dest=job["route"]
    require(dest=="local" or re.fullmatch(r"cv-[0-9a-f]{32}",dest))
    require(type(job["dim"]) is int and 1<=job["dim"]<=32768)
    out=json.loads(json.dumps(config))
    require(route(config)=="local" or re.fullmatch(r"cv-[0-9a-f]{32}",route(config)))
    require(not any(out["embedding"].get(k) for k in ("hybrid","sparse")))
    vdb=out["storage"].setdefault("vectordb",{})
    require(vdb.get("backend","local")=="local")
    vdb["name"]="cv_"+secrets.token_hex(12)
    dense=dict(provider="openai",model=LOCAL,api_base="http://indexer:8080/v1",encoding_format="float",dimension=512)
    if dest!="local":
        require(config["vlm"].get("api_base")=="http://web:8080/internal/knowledge/v1")
        dense.update(model=dest,dimension=job["dim"],api_base="http://web:8080/internal/knowledge/v1",
                     api_key=config["vlm"]["api_key"])
    out["embedding"]["dense"]=dense
    return out

def start(path,private=False):
    env=dict(os.environ,OPENVIKING_CONFIG_FILE=str(path))
    if private:
        env.update(OPENVIKING_SERVER_HOST="127.0.0.1",OPENVIKING_SERVER_PORT=str(PORT),OPENVIKING_WITH_BOT="0")
    args=["openviking-server","--host",env.get("OPENVIKING_SERVER_HOST","0.0.0.0"),
          "--port",env.get("OPENVIKING_SERVER_PORT","1933")]
    if env.get("OPENVIKING_WITH_BOT","1")=="1":args.append("--with-bot")
    return subprocess.Popen(args,env=env)

def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=90)

def wait_ready(proc,port):
    for _ in range(120):
        require(proc.poll() is None)
        try:
            with build_opener(ProxyHandler({})).open("http://127.0.0.1:"+str(port)+"/ready",timeout=2) as r:
                if r.status==200 and json.load(r).get("status")=="ready":return
        except (OSError,ValueError):pass
        time.sleep(1)
    raise TimeoutError()

@contextlib.contextmanager
def maintenance(config):
    path=HOME.with_name("maintenance.conf")
    tmp=json.loads(json.dumps(config))
    tmp.setdefault("compile_api",{})["scheduler_enabled"]=False
    tmp["server"].update(host="127.0.0.1",port=PORT)
    write(path,tmp)
    proc=start(path,True)
    try:
        wait_ready(proc,PORT)
        yield
    finally:
        stop(proc)
        path.unlink(missing_ok=True)

def check(port,key,before):
    require(before==inventory(port,key,before))
    for role,items in before.items():
        scopes={}
        for uri,r in items.items():
            if not r["size"] or not uri.endswith(".md"):continue
            if "/memories/experiences/" in uri:
                scopes.setdefault("experiences",uri)
            elif r["tags"]:
                scopes.setdefault("/".join(uri.split("/")[:5]),uri)
        c=member(port,key,role)
        for uri in scopes.values():
            data=c("search/find",dict(target_uri=uri,query="index",level=2,limit=1))["result"]
            require(any(row.get("access")!="denied" and row.get("uri")==uri
                        for group in ("resources","memories","skills") for row in data.get(group,[])))

def change(old,job,progress):
    new=candidate(old,job)
    key=old["server"]["root_api_key"]
    with maintenance(old):
        before=inventory(PORT,key,ROLES)
    progress("index",0)
    with maintenance(new):
        # Probe the real candidate route before native queues can retry bad dimensions.
        dense=new["embedding"]["dense"]
        payload=json.dumps(dict(input="Cogniva",model=dense["model"],encoding_format="float")).encode()
        headers={"Content-Type":"application/json"}
        if dense.get("api_key"):headers["Authorization"]="Bearer "+dense["api_key"]
        req=Request(dense["api_base"]+"/embeddings",payload,headers)
        with build_opener(ProxyHandler({})).open(req,timeout=60) as res:
            require(len(json.load(res)["data"][0]["embedding"])==dense["dimension"])
        rebuild(PORT,key,before,lambda role,n,f:progress("index",1+ROLES.index(role)))
    progress("verify",len(ROLES))
    with maintenance(new):check(PORT,key,before)
    # One atomic config replace is the commit point. Interrupted attempts never
    # publish the candidate and never resume by resubmitting external requests.
    write(HOME,new)

def startup(previous,active):
    # Persist the eventual outcome while the public endpoint is unavailable.
    # A second restart must neither lose a failure nor re-authorize a candidate.
    stage=previous.get("stage","ready")
    if stage in ("prepare","index","verify"):
        stage="done" if active==previous["target"] else "interrupted"
    elif stage=="starting":
        stage=previous.get("result","done")  # older workers used starting only after commit
    require(stage in ("ready","done","failed","interrupted"))
    return dict(id=previous.get("id",""),stage="starting",route=active,result=stage)

def run():
    pending=JOBS/"requests"
    pending.mkdir(mode=0o700,exist_ok=True)
    os.chown(pending,10001,10001)
    path=JOBS/"status.json"
    previous=json.loads(path.read_text()) if path.exists() else {}
    config=json.loads(HOME.read_text())
    info=startup(previous,route(config))
    fallback=None
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
    signal.signal(signal.SIGINT,lambda *_:sys.exit(0))
    while True:
        write(path,info)
        proc=None
        try:
            try:
                proc=start(HOME)
                wait_ready(proc,1933)
            except (OSError,ValueError):
                # Only the first public start of this exact candidate may fall
                # back. Once serving, a previous index could miss newer writes.
                if fallback is None or json.loads(HOME.read_text())!=config:raise
                if proc is not None:
                    stop(proc)
                    proc=None
                write(HOME,fallback)
                config,fallback=fallback,None
                info=startup(dict(id=info["id"],stage="failed"),route(config))
                continue
            fallback=None
            info["stage"]=info.pop("result")
            write(path,info)
            while proc.poll() is None:
                time.sleep(2)
                ticket=pending/"job.json"
                if not ticket.is_file() or ticket.is_symlink() or ticket.stat().st_size>400:continue
                try:job=json.loads(ticket.read_text())
                except (OSError,ValueError):continue
                if not isinstance(job,dict) or not re.fullmatch("[a-f0-9]{32}",str(job.get("id",""))):continue
                if job["id"]==info["id"]:continue
                info["id"]=job["id"]
                try:
                    require(job.get("route")!=route(config))
                    candidate(config,job)
                except (ValueError,TypeError,KeyError):
                    info["stage"]="failed"
                    write(path,info)
                    continue
                info["target"]=job["route"]
                info.update(stage="prepare",count=0,total=len(ROLES))
                write(path,info)
                break
            else:raise SystemExit(1)
        finally:
            if proc is not None:stop(proc)
        def progress(stage,count):
            info.update(stage=stage,count=count,total=len(ROLES))
            write(path,info)
        try:
            change(config,job,progress)
        except Exception as exc:
            print("Index change stopped",type(exc).__name__,flush=True)
        # Re-read the authoritative file even if a directory fsync failed
        # after the rename. The relay must serve only the committed route.
        old=config
        config=json.loads(HOME.read_text())
        active=route(config)
        result="done" if active==job["route"] else "failed"
        fallback=old if result=="done" else None
        info=startup(dict(id=job["id"],stage=result),active)

if __name__=="__main__":run()
