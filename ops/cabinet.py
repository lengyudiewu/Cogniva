"""OpenBao KV v2 stores the records and versions. SQLite indexes display labels only."""
from datetime import date, datetime
from urllib.error import HTTPError
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import json
import os
import re
import secrets
import time
import threading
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
        self.login()

    def login(self):
        self.started=time.monotonic()
        self.token=locker.call("auth/approle/login",locker.read("studio.json"))["auth"]["client_token"]

    def call(self,path,key,data=None,method=None,version=None):
        ensure(re.fullmatch("[0-9a-f]{32}",key),"api.object_missing")
        # Refresh before the three-minute AppRole lease expires during bulk reads.
        # Do not blindly resubmit a failed mutation.
        if time.monotonic()-self.started>=150:self.login()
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
    db.execute("""CREATE TABLE IF NOT EXISTS cabinet_requests(
        request TEXT PRIMARY KEY, id TEXT UNIQUE NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS cabinet_actions(
        id TEXT NOT NULL, version INTEGER NOT NULL, action TEXT NOT NULL, PRIMARY KEY(id,version))""")
    db.execute("""CREATE TABLE IF NOT EXISTS cabinet_pending(
        id TEXT PRIMARY KEY, action TEXT NOT NULL, previous INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS cabinet_labels(
       id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, expires TEXT NOT NULL,
       updated INTEGER NOT NULL, version INTEGER NOT NULL, favorite INTEGER DEFAULT 0, removed INTEGER DEFAULT 0)""")
    db.execute("CREATE INDEX IF NOT EXISTS cabinet_date ON cabinet_labels(removed,updated DESC,id)")
    db.execute("CREATE INDEX IF NOT EXISTS cabinet_kind ON cabinet_labels(removed,kind,updated DESC,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS cabinet_grants(
       id TEXT NOT NULL,actor TEXT NOT NULL,PRIMARY KEY(actor,id))""")

def sync(db,key,record,removed=False):
    if record.get("action") in ("create","edit","grant","restore","delete"):
        db.execute("INSERT OR REPLACE INTO cabinet_actions VALUES(?,?,?)",(key,record["version"],record["action"]))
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

def draft(d,old):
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
    return item

def save(store,key,d,old):
    body=draft(d,old)
    return store.put(key,body,old["version"] if old else 0)

def today(db):
    return datetime.now(ZoneInfo(db.execute("SELECT zone FROM owner").fetchone()[0] or "UTC")).date().isoformat()

def same_binding(a,b):
    if a and "cabinet" in a:
        return bool(b and all(a.get(k) and a[k]==b.get(k) for k in ("cabinet","url","id")))
    return a==b

def model_binding(db,key,actor):
    item=Store().read(key)
    v=item["values"]
    ensure(actor in ACTORS and actor in item.get("grants",[]) and
           (not item["expires"] or item["expires"]>=today(db)),"api.object_denied")
    ensure(item["kind"]=="api" and v.get("auth")=="bearer" and v.get("model"),"api.credential_use")
    check("api",v)
    return {"id":v["model"],"url":v["endpoint"].rstrip("/"),"provider":item["name"],"cabinet":key,"version":item["version"]},v["secret"]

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
    rows=db.execute("""SELECT l.*, EXISTS(SELECT 1 FROM cabinet_pending p
        WHERE p.id=l.id AND p.action='delete' AND p.previous=l.version-1 AND l.removed=0) AS deletePending
        FROM cabinet_labels l WHERE """+where+" ORDER BY "+order+",id LIMIT ? OFFSET ?",(*args,size,offset))
    items=[dict(dict(r),updated=r["updated"]//1000000,deletePending=bool(r["deletePending"])) for r in rows]
    counts=dict(db.execute("SELECT kind,count(*) FROM cabinet_labels WHERE removed=0 GROUP BY kind"))
    return dict(items=items,total=total,more=offset+size<total,counts=counts,types=TYPES,
                auth=AUTH,required=REQUIRED,actors=ACTORS,today=today(db))

def reveal(d):
    item=Store().read(d["id"])
    field=d["field"]
    ensure(int(d["version"])==item["version"],"api.object_conflict")
    ensure(field in protected(item["kind"],item["values"]) and item["values"].get(field),"api.invalid")
    return {"value":item["values"][field]}

def handle(db,action,d):
    index(db)
    if action=="retention":
        import retention
        return retention.settings(db,"cabinet",d)
    if action=="list":
        if db.execute("SELECT 1 FROM cabinet_pending LIMIT 1").fetchone():
            with MUTATIONS:reconcile(db,Store())
        return listing(db,d)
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
    if action=="read":
        item=store.read(key)
        pending=db.execute("SELECT 1 FROM cabinet_pending WHERE id=? AND action='delete' AND previous=?",
                           (key,item["version"]-1)).fetchone()
        return dict(view(key,item),deletePending=bool(pending and item.get("action")=="delete"))
    if action=="history":
        metadata=store.call("metadata",key)
        actions=dict(db.execute("SELECT version,action FROM cabinet_actions WHERE id=?",(key,)))
        return dict(items=[dict(version=int(version),created=info["created_time"],action=actions.get(int(version),""),
                    removed=bool(info.get("deletion_time")),destroyed=info["destroyed"])
            for version,info in sorted(metadata["versions"].items(),key=lambda p:int(p[0]),reverse=True)])
    ensure(action in ("save","grant","restore","delete","undelete"),"api.invalid")
    with MUTATIONS:
        if action=="save" and not key:return create(db,store,draft(d,None),d.get("request",""))
        return change(db,store,key,action,d)


# One web process, multiple request threads. A committed intent survives a lost
# KV acknowledgment or SQLite rollback. Never persist values or their digests.
MUTATIONS=threading.Lock()

def reserve(db,key,action,previous):
    db.execute("INSERT OR REPLACE INTO cabinet_pending VALUES(?,?,?)",(key,action,previous))
    db.commit()

def finish(db,key,item,removed=False):
    sync(db,key,item,removed)
    db.execute("DELETE FROM cabinet_pending WHERE id=?",(key,))
    db.commit()
    return dict(removed=True) if removed else view(key,item)

def deleted(db,key,version):
    # KV hides the soft-deleted body. The preceding indexed labels are unchanged.
    row=db.execute("SELECT name,kind,expires FROM cabinet_labels WHERE id=?",(key,)).fetchone()
    ensure(row,"api.object_conflict")
    return finish(db,key,dict(name=row[0],kind=row[1],expires=row[2],version=version,action="delete"),True)

def reconcile(db,store):
    # Listing repairs only projections. Never replay a write on a read request.
    # Also retire intents whose original state is confirmed unchanged, so a
    # failed request cannot permanently block an unrelated credential export.
    for key,action,previous in db.execute("SELECT * FROM cabinet_pending").fetchall():
        try:item=store.read(key)
        except HTTPError as exc:
            if exc.code!=404:raise
            if previous:
                if action not in ("delete","undelete"):raise
                meta=store.call("metadata",key)
                version=meta["current_version"]
                ensure(version==previous+int(action=="delete") and
                       meta["versions"][str(version)]["deletion_time"],"api.object_conflict")
                deleted(db,key,version)
                continue
        else:
            ensure(previous<=item["version"]<=previous+1,"api.object_conflict")
            if action=="delete" and item["version"]==previous+1:
                # The new version revoked grants. It is still readable in KV,
                # so a read only updates the index and retains the delete intent.
                ensure(item.get("action")=="delete" and not item.get("grants"),"api.object_conflict")
                if not db.execute("SELECT 1 FROM cabinet_labels WHERE id=? AND version=? AND removed=0",
                                  (key,item["version"])).fetchone():
                    sync(db,key,item)
                    db.commit()
                continue
            if item["version"]>previous or action=="undelete":
                finish(db,key,item)
                continue
        db.execute("DELETE FROM cabinet_pending WHERE id=?",(key,))
        db.commit()

def create(db,store,body,request=""):
    if request:
        ensure(re.fullmatch(r"[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}",request),"api.invalid")
        row=db.execute("SELECT id FROM cabinet_requests WHERE request=?",(request,)).fetchone()
        if row:
            key=row[0]
            try:item=store.read(key)
            except HTTPError as exc:
                if exc.code!=404:raise
                ensure(not db.execute("SELECT 1 FROM cabinet_labels WHERE id=?",(key,)).fetchone(),
                       "api.object_conflict")
                reserve(db,key,"save",0)
                return finish(db,key,store.put(key,body,0))
            ensure(item==dict(body,version=1),"api.object_conflict")
            if not db.execute("SELECT 1 FROM cabinet_labels WHERE id=?",(key,)).fetchone():
                return finish(db,key,item)
            return view(key,item)
        key=secrets.token_hex(16)
        db.execute("INSERT INTO cabinet_requests VALUES(?,?)",(request,key))
        reserve(db,key,"save",0)
        return finish(db,key,store.put(key,body,0))
    # Legacy forms have no request identifier. Only compare unacknowledged creates.
    for key, in db.execute("""SELECT id FROM cabinet_pending WHERE previous=0
                              AND id NOT IN (SELECT id FROM cabinet_requests)""").fetchall():
        try:item=store.read(key)
        except HTTPError as exc:
            if exc.code!=404:raise
            continue
        if item==dict(body,version=1):return finish(db,key,item)
    key=secrets.token_hex(16)
    reserve(db,key,"save",0)
    return finish(db,key,store.put(key,body,0))

def create_embedding(db,values):
    # The vector flow has already obtained explicit consent for this one use.
    index(db)
    body=draft(dict(kind="api",name=values["model"],values=json.dumps(values)),None)
    body["grants"]=["knowledge"]
    with MUTATIONS:return create(db,Store(),body)

def change(db,store,key,action,d):
    version=int(d.get("version","0"))
    ensure(version>0,"api.object_conflict")
    intent=db.execute("SELECT previous FROM cabinet_pending WHERE id=? AND action=?",(key,action)).fetchone()
    if intent and action=="delete" and version==intent[0]+1:
        version=intent[0]  # The current list can show the already-revoked version.
    pending=intent and intent[0]==version
    completed=action=="delete" and not pending and db.execute("""SELECT 1 FROM cabinet_labels l
        JOIN cabinet_actions a USING(id,version) WHERE l.id=? AND l.version=? AND l.removed=1 AND a.action='delete'""",
        (key,version+1)).fetchone()
    if action=="undelete" or (action=="delete" and (pending or completed)):
        meta=store.call("metadata",key)
        current=meta["current_version"]
        removed=meta["versions"][str(current)]["deletion_time"]
        if action=="undelete":
            ensure(current==version and (pending or removed),"api.object_conflict")
            if removed:
                reserve(db,key,action,version)
                store.call("undelete",key,{"versions":[version]})
            return finish(db,key,store.read(key))
        if current==version+1 and removed:
            return dict(removed=True) if completed else deleted(db,key,current)
        ensure(not completed,"api.object_conflict")
    current=store.read(key)
    retry=current["version"]!=version
    if retry:
        ensure(pending and current["version"]==version+1,"api.object_conflict")
    old=store.read(key,version) if retry else current
    if action=="save":
        body=draft(d,old)
    else:
        body=dict(old)
        body.pop("version")
        body.update(action=action,grants=[])
        if action=="grant":
            grants=[a for a in ACTORS if d.get(a)=="1"]
            ensure(not grants or (body["kind"]=="api" and body["values"].get("auth")=="bearer"
                   and body["values"].get("model")),"api.credential_use")
            # Check the owner's current date when the grant is committed. A
            # retried successful write only repairs its index, never adds a grant.
            if not retry and set(grants)-set(old.get("grants",[])):
                ensure(not old["expires"] or old["expires"]>=today(db),"api.object_denied")
            body["grants"]=grants
        elif action=="restore":
            number=int(d["target"])
            ensure(0<number<version,"api.invalid")
            prior=store.read(key,number)
            body.update({k:prior[k] for k in ("values","purpose","name","expires")})
    if retry:
        ensure(current==dict(body,version=version+1),"api.object_conflict")
        result=current
    else:
        reserve(db,key,action,version)
        result=store.put(key,body,version)
    if action=="delete":store.call("delete",key,{"versions":[result["version"]]})
    return finish(db,key,result,action=="delete")
