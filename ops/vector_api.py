"""Owner-selected embedding routes. Provider keys stay in OpenBao."""
import hmac
import json
import math
import re
import os
from pathlib import Path
import secrets
import threading
from urllib.request import Request,ProxyHandler,build_opener
import cabinet,locker,studio,viking
from studio import ensure

HOME=Path("/vectors")
GUARD=threading.Lock()
BUSY=("queued","prepare","index","verify","starting")

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS embedding_routes(
        alias TEXT PRIMARY KEY, binding TEXT NOT NULL, dimension INTEGER NOT NULL)""")

def route(db,alias):
    row=db.execute("SELECT binding,dimension FROM embedding_routes WHERE alias=?",(alias,)).fetchone()
    ensure(row,"api.vector_missing")
    return json.loads(row[0]),row[1]

def status(db):
    try:state=json.loads((HOME/"status.json").read_bytes())
    except FileNotFoundError:return dict(stage="unavailable",model="",count=0,total=0)
    try:job=json.loads((HOME/"requests"/"job.json").read_bytes())
    except FileNotFoundError:job={}
    if job and state.get("id")!=job["id"]:
        state.update(stage="queued",target=job["route"],count=0)
    active=state["route"]
    name,dim="BGE · bge-small-zh-v1.5",512
    if active!="local":
        record,dim=route(db,active)
        name=record["id"]
    return dict(stage=state["stage"],local=active=="local",model=name,dim=dim,
                key=record["cabinet"] if active!="local" else "",
                count=state.get("count",0),total=state.get("total",9))

def embed(url,model,key,inputs,dim=None):
    payload=json.dumps(dict(model=model,input=inputs,encoding_format="float")).encode()
    req=Request(url.rstrip("/")+"/embeddings",payload,{"Content-Type":"application/json","Authorization":"Bearer "+key})
    with build_opener(ProxyHandler({}),viking.Direct()).open(req,timeout=45) as r:
        data=json.loads(r.read(16000000))
    rows=data["data"]
    ensure(isinstance(rows,list) and len(rows)==(1 if isinstance(inputs,str) else len(inputs)),"api.vector_test")
    for i,row in enumerate(rows):
        values=row["embedding"]
        if dim is None:dim=len(values)
        ensure(row.get("index",i)==i and isinstance(values,list) and len(values)==dim and 1<=dim<=32768 and
               all(type(v) in (float,int) and math.isfinite(v) for v in values) and any(values),"api.vector_test")
    return data,dim

def estimate():
    count=0
    for role in viking.READERS:
        c=viking.Client(role)
        roots=["viking://user/"+role]
        if role=="owner":roots+=["viking://resources","viking://agent/skills"]
        for root in roots:
            page=c.ls(root,recursive="true",limit=250,timeout=2)
            count+=sum(1 for r in page["result"] if not r["isDir"] and "/sessions/" not in r["uri"])
            if page.get("has_more"):return dict(count=count,more=True)
    return dict(count=count,more=False)

def select(db,d):
    schema(db)
    state=status(db)
    if d.get("action")=="status":return state
    if d.get("action")=="estimate":return estimate()
    if d.get("action")=="options":
        return dict(state,models=[dict(key=v["cabinet"],name=v["provider"],id=v["id"])
                              for v in cabinet.available_models(db,"knowledge").values()])
    ensure(d.get("action")=="change" and state["stage"] not in (*BUSY,"unavailable"),"api.vector_busy")
    alias="local"
    dim=512
    pick=d.get("pick","")
    if pick=="local":
        ensure(not state["local"],"api.invalid")
    else:
        ensure(d.get("allow")=="1","api.vector_consent")
        if pick=="new":
            values={k:d.get(k,"").strip() for k in ("model","endpoint","secret")}
            values["auth"]="bearer"
            ensure(values["model"] and len(values["model"])<=90,"api.credential_fields")
            cabinet.check("api",values)
            url,model,key=values["endpoint"],values["model"],values["secret"]
        else:
            binding,key=cabinet.model_binding(db,pick,"knowledge")
            url,model=binding["url"],binding["id"]
        try:_,dim=embed(url,model,key,"Cogniva")
        except (OSError,ValueError,KeyError,TypeError,OverflowError):raise studio.Issue("api.vector_test") from None
        if pick=="new":
            created=cabinet.handle(db,"save",dict(kind="api",name=model,values=json.dumps(values)))
            cabinet.handle(db,"grant",dict(id=created["id"],version=created["version"],knowledge="1"))
            binding,_=cabinet.model_binding(db,created["id"],"knowledge")
        alias="cv-"+secrets.token_hex(16)
        db.execute("INSERT INTO embedding_routes VALUES(?,?,?)",(alias,json.dumps(binding),dim))
    db.commit()
    job=dict(id=secrets.token_hex(16),route=alias,dim=dim)
    path=HOME/"requests"/"job.json"
    tmp=path.with_suffix(".tmp")
    with tmp.open("w") as f:
        json.dump(job,f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)
    return status(db)

def relay(env,start,connect):
    def fail(code):
        start(code,[("Content-Type","application/json")])
        return [b'{"error":{"message":"Embedding unavailable"}}']
    try:
        if env["REQUEST_METHOD"]!="POST" or not hmac.compare_digest(
            env.get("HTTP_AUTHORIZATION","").encode(),("Bearer "+locker.vault("ov-compile")).encode()):
            return fail("403 Forbidden")
        length=int(env.get("CONTENT_LENGTH") or 0)
        if not 0<length<4000000:return fail("400 Bad Request")
        data=json.loads(env["wsgi.input"].read(length))
        alias=data["model"]
        if not isinstance(alias,str) or not re.fullmatch("cv-[0-9a-f]{32}",alias):return fail("403 Forbidden")
        state=json.loads((HOME/"status.json").read_bytes())
        if alias!=state["route"] and not (state["stage"] in BUSY and alias==state.get("target")):
            return fail("403 Forbidden")
        with connect() as db:
            binding,dim=route(db,alias)
            current,key=cabinet.model_binding(db,binding["cabinet"],"knowledge")
            if any(current[k]!=binding[k] for k in ("id","url","cabinet")):return fail("403 Forbidden")
        result,_=embed(current["url"],current["id"],key,data["input"],dim)
        result["model"]=alias
        if result.get("usage"):
            import meter
            with connect() as db:meter.record(db,"knowledge",current["id"],result["usage"],endpoint=current["url"])
    except (studio.Issue,OSError,KeyError,TypeError,ValueError,OverflowError):
        return fail("503 Service Unavailable")
    start("200 OK",[("Content-Type","application/json"),("Cache-Control","no-store")])
    return [json.dumps(result).encode()]
