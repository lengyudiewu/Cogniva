"""OpenBao KV v2 stores the records and versions. SQLite indexes display labels only."""
from datetime import date, datetime, timezone
from urllib.error import HTTPError
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import json
import os
import re
import secrets
import time
import locker
import studio
from studio import ensure

# The same schema renders the web form and validates the submitted field set.
# Lower-case keys are display metadata, an asterisk marks a protected value.
TYPES={
    "login": ["site","username","*password"],
    "api": ["endpoint","auth","model","*secret"],
    "pair": ["endpoint","region","*access","*secret"],
    "ssh": ["host","port","username","method","*password"],
    "oauth": ["issuer","endpoint","client","*secret","*refresh","scope"],
    "database": ["driver","host","port","database","username","*password"],
    "certificate": ["domain","*certificate","*private","*passphrase"],
    "webhook": ["*hook","*secret"],
    "note": ["*note"],
    "custom": ["field","*value"]
}
AUTH={
    "bearer":["model","*secret"], "key":["*secret"], "basic":["username","*password"],
    "header":["header","*secret"], "query":["parameter","*secret"], "cookie":["*cookie"],
    "oauth":["client","*secret","*refresh"], "mtls":["*certificate","*private","*passphrase"],
    "signature":["*access","*secret"], "custom":["field","*value"]
}
REQUIRED={"login":["username","password"],"pair":["access","secret"],
          "ssh":["host","username"],"database":["host","username","password"],
          "oauth":["client","secret"],"certificate":["certificate"],"webhook":["hook"],
          "note":["note"],"custom":["field","value"]}
ACTORS=("knowledge","hermes","codex","dot","grok")

def fields(kind,values):
    ensure(kind in TYPES,"api.credential_type")
    if kind=="ssh":
        ensure(values.get("method") in ("password","private"),"api.credential_type")
        return TYPES[kind][:-1]+(["*private","*passphrase"] if values["method"]=="private" else ["*password"])
    if kind=="api":
        ensure(values.get("auth") in AUTH,"api.credential_type")
        return TYPES[kind][:2]+AUTH[values["auth"]]
    return TYPES[kind]

def protected(kind,values):
    return {k[1:] for k in fields(kind,values) if k.startswith("*")}

def valid_url(url, https=False):
    try:
        parsed=urlsplit(url)
        return bool(parsed.hostname and parsed.scheme in (("https",) if https else ("https","http")) and
                    not (parsed.username or parsed.password or parsed.fragment or parsed.query)
                    and not re.search(r"[\s\\]",url) and (parsed.port is None or parsed.port>0))
    except ValueError:return False

def check(kind,values):
    spec=fields(kind,values)
    allowed={k.lstrip("*") for k in spec}
    ensure(not set(values)-allowed,"api.credential_fields")
    required=list(REQUIRED.get(kind,()))
    if kind=="api":required.extend(k.lstrip("*") for k in spec[2:] if k not in ("model","*passphrase","*refresh"))
    if kind=="ssh":required.append(values["method"])
    ensure(all(values.get(k,"").strip() for k in required),"api.credential_fields")
    for k,v in values.items():
        ensure(len(v)<=(160000 if k in protected(kind,values) else 500),"api.credential_fields")
        if k in ("site","endpoint","issuer") and v:
            ensure(valid_url(v) or v==os.environ.get("TEST_MODEL"),"api.credential_url")
        if k=="port" and v:ensure(v.isascii() and v.isdigit() and 1<=int(v)<=65535,"api.credential_port")
        if k=="private" and v:
            ensure("PRIVATE KEY-----" in v and "-----END " in v,"api.private_format")
        if k=="certificate" and v:ensure("BEGIN CERTIFICATE" in v,"api.cert_format")
    if values.get("hook"):
        ensure(urlsplit(values["hook"]).scheme=="https" and urlsplit(values["hook"]).hostname,"api.https")
    if kind=="api" and values["auth"]=="bearer":
        ensure(values["secret"].isascii() and values["secret"].isprintable(),"api.key")
        if values.get("model"):
            ensure(valid_url(values.get("endpoint",""),True) or
                   (os.getenv("TEST_MODEL") and values.get("endpoint")==os.getenv("TEST_MODEL")),"api.https")
            ensure(len(values["model"])<=160 and not re.search(r"\s",values["model"]),"api.model_name")

class Store:
    def __init__(self):
        self.token=locker.call("auth/approle/login",locker.read("studio.json"))["auth"]["client_token"]

    def call(self,path,key,data=None,method=None,version=None):
        ensure(re.fullmatch("[0-9a-f]{32}",key),"api.object_missing")
        url="cabinet/"+path+"/items/"+key
        if version is not None:url+="?version="+str(int(version))
        return locker.call(url,data,self.token,method).get("data",{})

    def read(self,key,version=None):
        data=self.call("data",key,version=version)
        return dict(data["data"],version=data["metadata"]["version"])

    def put(self,key,body,expected):
        try:
            result=self.call("data",key,{"options":{"cas":expected},"data":body})
        except HTTPError as e:
            if e.code in (400,409,412):raise studio.Issue("api.object_conflict") from None
            raise
        return dict(body,version=result["version"])

def index(db):
    db.execute("""CREATE TABLE IF NOT EXISTS cabinet_labels(
       id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, expires TEXT NOT NULL,
       updated INTEGER NOT NULL, version INTEGER NOT NULL, favorite INTEGER DEFAULT 0, removed INTEGER DEFAULT 0)""")
    db.execute("CREATE INDEX IF NOT EXISTS cabinet_date ON cabinet_labels(removed,updated DESC,id)")
    db.execute("CREATE INDEX IF NOT EXISTS cabinet_kind ON cabinet_labels(removed,kind,updated DESC,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS cabinet_grants(
       id TEXT NOT NULL,actor TEXT NOT NULL,PRIMARY KEY(actor,id))""")

def sync(db,key,record,removed=False):
    db.execute("""INSERT INTO cabinet_labels(id,name,kind,expires,updated,version,removed)
        VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,kind=excluded.kind,
        expires=excluded.expires,updated=excluded.updated,version=excluded.version,removed=excluded.removed
        WHERE excluded.version>=cabinet_labels.version""",
        (key,record["name"],record["kind"],record["expires"],time.time_ns(),record["version"],int(removed)))

    if db.execute("SELECT version FROM cabinet_labels WHERE id=?",(key,)).fetchone()[0]==record["version"]:
        db.execute("DELETE FROM cabinet_grants WHERE id=?",(key,))
        if not removed:
            db.executemany("INSERT INTO cabinet_grants(id,actor) VALUES(?,?)",
                           [(key,a) for a in record.get("grants",[])])

def view(key,item):
    hidden=protected(item["kind"],item["values"])
    return dict(id=key,name=item["name"],kind=item["kind"],expires=item["expires"],version=item["version"],
        grants=item.get("grants",[]),purpose=item.get("purpose",""),
        values={k:v for k,v in item["values"].items() if k not in hidden},
        filled=[k for k in hidden if item["values"].get(k)])

def save(store,key,d,old):
    kind=d.get("kind","")
    ensure(not old or kind==old["kind"],"api.credential_type")
    name=d.get("name","").strip()
    purpose=d.get("purpose","").strip()
    ensure(0<len(name)<=90 and len(purpose)<=260,"api.credential_name")
    expires=d.get("expires","")
    if expires:
        try:ensure(date.fromisoformat(expires).isoformat()==expires,"api.credential_date")
        except ValueError:raise studio.Issue("api.credential_date") from None
    values=json.loads(d.get("values","{}"))
    ensure(isinstance(values,dict) and all(type(v)==str for v in values.values()),"api.credential_fields")
    prior=old["values"] if old else {}
    secret_names=protected(kind,values)
    binding=("endpoint","issuer","host","port","site","auth","method","client","username","model","header","parameter")
    changed=old and any(prior.get(k,"")!=values.get(k,"") for k in binding)
    for k in secret_names:
        if k not in values and prior.get(k):
            ensure(not changed,"api.credential_reenter")
            values[k]=prior[k]
    check(kind,values)
    grants=old.get("grants",[]) if old and not changed else []
    item=dict(kind=kind,name=name,purpose=purpose,expires=expires,values=values,grants=grants,
              action="edit" if old else "create")
    return store.put(key,item,old["version"] if old else 0)

def today(db):
    return datetime.now(ZoneInfo(db.execute("SELECT zone FROM owner").fetchone()[0] or "UTC")).date().isoformat()

def model_binding(db,key,actor):
    item=Store().read(key)
    v=item["values"]
    ensure(actor in ACTORS and actor in item.get("grants",[]) and
           (not item["expires"] or item["expires"]>=today(db)),"api.object_denied")
    ensure(item["kind"]=="api" and v.get("auth")=="bearer" and v.get("model"),"api.credential_use")
    check("api",v)
    return {"id":v["model"],"url":v["endpoint"].rstrip("/"),"provider":item["name"],"cabinet":key},v["secret"]

def available_models(db,actor):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cabinet_labels'").fetchone():return {}
    result={}
    index(db)
    for row in db.execute("""SELECT l.id FROM cabinet_labels l JOIN cabinet_grants g USING(id)
          WHERE g.actor=? AND l.removed=0 AND l.kind='api' ORDER BY l.name""",(actor,)):
        try:route,_=model_binding(db,row[0],actor)
        except studio.Issue:continue
        except HTTPError as e:
            if e.code==404:continue
            raise
        result["kv-"+row[0]]=route
    return result

def consult(db,role,args):
    if "model" not in args:
        return [dict(id=r["cabinet"],label=r["provider"],model=r["id"]) for r in available_models(db,role).values()]
    route,key=model_binding(db,args["model"],role)
    result=studio.http(route["url"]+"/chat/completions",dict(model=route["id"],stream=False,
         messages=[dict(role="user",content=args["question"])]),{"Authorization":"Bearer "+key},timeout=90)
    import meter
    meter.record(db,role,route['id'],result.get('usage'),endpoint=route["url"])
    return dict(answer=result["choices"][0]["message"]["content"])

def listing(db,d):
    from knowledge import page_args
    size,offset=page_args(d)
    category=d.get("filter","all")
    terms=["removed=?"]
    args=[int(category=="trash")]
    if category=="stars":terms.append("favorite=1")
    elif category in TYPES:
        terms.append("kind=?")
        args.append(category)
    else:ensure(category in ("trash","all"),"api.invalid")
    if q:=d.get("query","").strip():
        terms.append("instr(lower(name),lower(?))>0")
        args.append(q[:200])
    where=" AND ".join(terms)
    total=db.execute("SELECT count(*) FROM cabinet_labels WHERE "+where,args).fetchone()[0]
    order={"name":"name COLLATE NOCASE","expires":"expires='',expires","oldest":"updated"}.get(d.get("sort"),"updated DESC")
    rows=db.execute("SELECT * FROM cabinet_labels WHERE "+where+" ORDER BY "+order+",id LIMIT ? OFFSET ?",(*args,size,offset))
    items=[dict(dict(r),updated=r["updated"]//1000000) for r in rows]
    counts=dict(db.execute("SELECT kind,count(*) FROM cabinet_labels WHERE removed=0 GROUP BY kind"))
    return dict(items=items,total=total,more=offset+size<total,counts=counts,types=TYPES,
                auth=AUTH,actors=ACTORS,today=today(db))

def reveal(d):
    item=Store().read(d["id"])
    field=d["field"]
    ensure(int(d["version"])==item["version"],"api.object_conflict")
    ensure(field in protected(item["kind"],item["values"]) and item["values"].get(field),"api.invalid")
    return {"value":item["values"][field]}

def handle(db,action,d):
    index(db)
    if action=="list":return listing(db,d)
    key=d.get("id","")
    if action=="verify":
        # Test a configured OpenAI-compatible model route without exposing its key to the caller.
        item=Store().read(key)
        ensure(int(d["version"])==item["version"],"api.object_conflict")
        values=item["values"]
        ensure(item["kind"]=="api" and values.get("auth")=="bearer" and values.get("model"),"api.credential_use")
        check("api",values)
        ensure(not item["expires"] or item["expires"]>=today(db),"api.object_denied")
        try:
            result=studio.http(values["endpoint"].rstrip("/")+"/models",None,
                               {"Authorization":"Bearer "+values["secret"]},timeout=12)
            return {"matched":any(r.get("id")==values["model"] for r in result.get("data",[]))}
        except (HTTPError,ValueError,OSError,AttributeError):
            raise studio.Issue("api.model_list_failed") from None
    if action=="star":
        db.execute("UPDATE cabinet_labels SET favorite=? WHERE id=? AND removed=0",(int(d.get("value")=="1"),key))
        return dict(ok=True)
    store=Store()
    if action=="save" and not key:
        key=secrets.token_hex(16)
        result=save(store,key,d,None)
    elif action=="history":
        metadata=store.call("metadata",key)
        return dict(items=[dict(version=int(version),created=info["created_time"],
                    removed=bool(info.get("deletion_time")),destroyed=info["destroyed"])
            for version,info in sorted(metadata["versions"].items(),key=lambda p:int(p[0]),reverse=True)])
    elif action=="undelete":
        meta=store.call("metadata",key)
        version=int(d.get("version","0"))
        ensure(meta["current_version"]==version and meta["versions"][str(version)]["deletion_time"],"api.object_conflict")
        store.call("undelete",key,{"versions":[version]})
        result=store.read(key)
    else:
        old=store.read(key)
        if action=="read":return view(key,old)
        version=int(d.get("version","0"))
        ensure(old["version"]==version,"api.object_conflict")
        if action=="save":
            result=save(store,key,d,old)
        else:
            body=dict(old)
            body.pop("version")
            body.update(action=action,grants=[])
            if action=="grant":
                grants=[a for a in ACTORS if d.get(a)=="1"]
                ensure(not grants or (body["kind"]=="api" and body["values"].get("auth")=="bearer"
                       and body["values"].get("model")),"api.credential_use")
                body["grants"]=grants
            elif action=="restore":
                number=int(d["target"])
                ensure(0<number<version,"api.invalid")
                prior=store.read(key,number)
                body.update({k:prior[k] for k in ("values","purpose","name","expires")})
            elif action!="delete":raise studio.Issue("api.invalid")
            result=store.put(key,body,version)
            if action=="delete":
                store.call("delete",key,{"versions":[result["version"]]})
                sync(db,key,result,True)
                return dict(removed=True)
    sync(db,key,result)
    return view(key,result)
