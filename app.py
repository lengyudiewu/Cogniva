"""Single-owner Cogniva web service. Business integrations run separately."""
import studio
import desktop, cloud, i18n, public_site, resources
from urllib.parse import parse_qs, urlsplit, quote, unquote
from functools import lru_cache
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import sys
import time
import urllib.request
from urllib.error import HTTPError
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http import HTTPStatus
from http.cookies import SimpleCookie, CookieError
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

BASE = Path(__file__).resolve().parent
STATE = Path(os.environ.get("COGNIVA_DATA", "/state"))
resources.ROOTS["local"]=STATE/"resources"
resources.ROOTS["extra"]=Path("/resources/files")
COOKIE = "cogniva_" + os.environ.get("INSTANCE", "local")
ORIGIN = os.environ.get("PUBLIC_ORIGIN", "").rstrip("/")
ZONES = sorted(available_timezones() - {"localtime","Factory"})
TTL = 12 * 3600
IDLE_MINUTES = (5,15,30,60,120,240,720)
ASSETS = {"/resources-ui.js":("resources-ui.js","text/javascript; charset=utf-8"),
          "/resource-api.js":("resource-api.js","text/javascript; charset=utf-8"),
          "/resources.js":("resources.js","text/javascript; charset=utf-8"),
          "/resources.css":("resources.css","text/css; charset=utf-8"),
          "/library.js":("library.js","text/javascript; charset=utf-8"),
          "/portraits.css":("portraits.css","text/css; charset=utf-8"),
          "/portraits.png":("portraits.png","image/png"),
          "/motion.js":("motion.js","text/javascript; charset=utf-8"),
          "/bloub.js":("bloub.js","text/javascript; charset=utf-8"),
          "/map.js":("map.js","text/javascript; charset=utf-8"),
          "/portal.css":("portal.css","text/css; charset=utf-8"),
          "/office.js":("office.js","text/javascript; charset=utf-8"),
          "/migration.js":("migration.js","text/javascript; charset=utf-8"),
          "/migration.css":("migration.css","text/css; charset=utf-8"),
          "/planner.js":("planner.js","text/javascript; charset=utf-8"),
          "/planner.css":("planner.css","text/css; charset=utf-8"),
          "/cert-zip.js":("cert-zip.js","text/javascript; charset=utf-8"),
          "/jszip.js":("jszip.js","text/javascript; charset=utf-8"),
          "/date-time.js":("date-time.js","text/javascript; charset=utf-8"),
          "/date-time.css":("date-time.css","text/css; charset=utf-8"),
          "/portal.js":("portal.js","text/javascript; charset=utf-8"),
          "/library.css":("library.css","text/css; charset=utf-8"),
          "/cogniva.svg":("cogniva.svg","image/svg+xml"),
          "/cogniva-3126ce85dab1.png":("cogniva-3126ce85dab1.png","image/png"),
          "/favicon.ico":("favicon.ico","image/x-icon"),
          "/openai.svg":("openai.svg","image/svg+xml"),
          "/grok.svg":("grok.svg","image/svg+xml"),
          "/codex.png":("codex.png","image/png"),
          "/hermes.png":("hermes.png","image/png"),
          "/dots.js":("dots.js","text/javascript; charset=utf-8"),"/locale.js":("locale.js","text/javascript; charset=utf-8"),"/zones.js":("zones.js","text/javascript; charset=utf-8"),"/picker.js":("picker.js","text/javascript; charset=utf-8"),"/codex.svg":("codex.svg","image/svg+xml"),"/desktop.js":("desktop.js","text/javascript; charset=utf-8"),"/desktop.css":("desktop.css","text/css; charset=utf-8"),"/hermes.svg": ("hermes.svg","image/svg+xml"),"/": ("index.html","text/html; charset=utf-8"),
          "/app.js": ("app.js","text/javascript; charset=utf-8"),
          "/studio.js":("studio.js","text/javascript; charset=utf-8"),
          "/studio.css":("studio.css","text/css; charset=utf-8"),
          "/app.css": ("app.css","text/css; charset=utf-8"),
          "/mountains.webp": ("mountains.webp","image/webp"),
          "/ridges.svg": ("ridges.svg","image/svg+xml"),
          "/mountains.svg": ("mountains.svg","image/svg+xml")}
PROBES = {"indexer":"http://indexer:8080/health",
          "paperclip":"http://paperclip:3100/api/health",
          "openviking":"http://openviking:1933/ready",
          "openbao":"http://openbao:8200/v1/sys/health"}

@contextmanager
def connect():
    with_db = sqlite3.connect(STATE/"space.db",timeout=6)
    with_db.row_factory = sqlite3.Row
    try:
        with with_db:
            yield with_db
    finally:
        with_db.close()

def encode(password, salt):
    return hashlib.scrypt(password.encode(),salt=salt,n=32768,r=8,p=3,maxmem=64*1024**2)

def session_schema(db):
    if "idle_minutes" not in {r["name"] for r in db.execute("PRAGMA table_info(owner)")}:
        db.execute("ALTER TABLE owner ADD COLUMN idle_minutes INTEGER NOT NULL DEFAULT 30")
    if "idle_until" not in {r["name"] for r in db.execute("PRAGMA table_info(sessions)")}:
        db.execute("ALTER TABLE sessions ADD COLUMN idle_until INTEGER NOT NULL DEFAULT 0")
        db.execute("UPDATE sessions SET idle_until=?",(int(time.time())+1800,))

def initialize(secret):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS owner(
          id INTEGER PRIMARY KEY CHECK(id=1), salt BLOB, digest BLOB,
          zone TEXT, step TEXT NOT NULL DEFAULT 'choose',
          failures INTEGER DEFAULT 0, until INTEGER DEFAULT 0,
          collapsed INTEGER DEFAULT 0, started INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(
          key TEXT PRIMARY KEY, expires INTEGER NOT NULL);
        """)
        session_schema(db)
        studio.dbinit(db)
        desktop.init(db)
        cloud.delivery_schema(db)
        db.execute("CREATE TABLE IF NOT EXISTS external_members(kind TEXT PRIMARY KEY,agent TEXT,name TEXT)")
        cloud.link_schema(db)
        if not db.execute("SELECT 1 FROM owner").fetchone():
            if len(secret)<12:
                raise SystemExit(i18n.text("zh-CN","api.setup_missing"))
            salt=secrets.token_bytes(24)
            db.execute("INSERT OR IGNORE INTO owner(id,salt,digest) VALUES (1,?,?)",
                       (salt,encode(secret,salt)))

def rotate(db,password):
    salt=secrets.token_bytes(24)
    db.execute("UPDATE owner SET salt=?,digest=?,failures=0,until=0,started=1",
               (salt,encode(password,salt)))
    db.execute("DELETE FROM sessions")

def service_json(url):
    req=urllib.request.Request(url,headers={"Accept":"application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=2) as resp:
        return json.load(resp)

def probe(service):
    try:
        obj=service_json(PROBES[service])
        if service=="openbao":
            return obj.get("initialized") is True and obj.get("sealed") is False
        return obj.get("status")==("ready" if service=="openviking" else "ok")
    except Exception:
        return False

def collaboration_starting(db,origin):
    try:age=time.time()-(public_site.ROOT/"domain").stat().st_mtime
    except FileNotFoundError:return False
    if not 0<=age<45:return False
    # The old process can still report healthy before site.mjs observes the change.
    if age<3 or not probe("paperclip"):return True
    if not origin.startswith("https://") or not db.execute("SELECT 1 FROM external_members LIMIT 1").fetchone():
        return False
    try:
        info=service_json("http://paperclip:3100/.well-known/oauth-protected-resource/mcp/runner")
        return info.get("resource")!=origin+"/mcp/runner"
    except (OSError,ValueError):
        return True

def checks():
    with ThreadPoolExecutor(max_workers=4) as pool:
        result=dict(zip(PROBES,pool.map(probe,PROBES)))
    result["openviking"]=result.pop("indexer") and result["openviking"]
    with connect() as db:
        result["database"]=bool(db.execute("SELECT 1 FROM owner").fetchone())
    return {"web":all((BASE/"web"/f).is_file() for f,_ in ASSETS.values()),**result}

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def cookie_name(origin):
    # Browsers won't let HTTP replace a Secure cookie left on the same host.
    return COOKIE+"_http" if origin.startswith("http://") and public_site.ENABLED else COOKIE

def session_key(origin,token):
    return digest(origin+"|"+token)

def read_session(env):
    jar=SimpleCookie()
    try:
        jar.load(env.get("HTTP_COOKIE",""))
    except CookieError:
        return ""
    origin=env.get("cogniva.origin","")
    name=cookie_name(origin)
    return session_key(origin,jar[name].value) if name in jar else ""

def cookie(key,origin):
    secure="; Secure" if origin.startswith("https://") else ""
    return ("Set-Cookie",f"{cookie_name(origin)}={key}; Path=/; HttpOnly; SameSite=Strict; Max-Age={TTL if key else 0}{secure}")

class Failure(Exception):
    def __init__(self,status,message,params=None):
        self.params=params
        self.status,self.message=status,message

def verify_owner(db,password,now,username="admin",*,reauth=False):
    db.execute("BEGIN IMMEDIATE")
    owner=db.execute("SELECT * FROM owner").fetchone()
    if owner["until"]>now:
        raise Failure(429,"api.too_many_attempts")
    match=hmac.compare_digest(owner["digest"],encode(password,owner["salt"]))
    if not match or username!="admin":
        fails=owner["failures"]+1
        db.execute("UPDATE owner SET failures=?,until=?",(fails%6,now+60 if fails>=6 else 0))
        db.commit()
        if reauth:raise Failure(400,"api.password_wrong")
        raise Failure(401,"api.login_invalid")
    db.execute("UPDATE owner SET failures=0,until=0")

def login(db,form,now,origin):
    verify_owner(db,form.get("password",""),now,form.get("username",""))
    return new_session(db,now,origin)

def new_session(db,now,origin):
    sid=secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires<=? OR idle_until<=?",(now,now))
    db.execute("INSERT INTO sessions SELECT ?,?,?+idle_minutes*60 FROM owner",(session_key(origin,sid),now+TTL,now))
    return {"ok":True},[cookie(sid,origin)]

def current(db,sid):
    now=int(time.time())
    row=db.execute("""SELECT zone,step,collapsed,started,idle_minutes,min(expires,idle_until)-? AS remaining
                   FROM owner JOIN sessions ON sessions.key=? WHERE expires>? AND idle_until>?""",
                   (now,sid,now,now)).fetchone()
    if not row:
        raise Failure(401,"api.login_required")
    return dict(row)

def desktop_hash():
    exe=BASE/"desktop/cogniva-codex.exe"
    if not exe.is_file():return ""
    meta=exe.stat()
    return _fingerprint(exe,meta.st_ino,meta.st_size,meta.st_mtime_ns)

@lru_cache(maxsize=1)
def _fingerprint(exe,inode,size,modified):
    with exe.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()

def checked_zone(value):
    if value not in ZONES:
        raise Failure(400,"api.zone")
    ZoneInfo(value)
    return value

def api(env,path):
    method=env["REQUEST_METHOD"]
    change=method=="POST"
    if method not in ("GET","POST"):
        raise Failure(405,"api.method")
    form={}
    if change and path in ("/api/migration/chunk","/api/resources/upload"):
        if env.get("HTTP_X_COGNIVA")!="1" or env.get("CONTENT_TYPE")!="application/octet-stream":
            raise Failure(403,"api.submit")
    elif change:
        if env.get("HTTP_X_COGNIVA")!="1" or env.get("CONTENT_TYPE","").split(";")[0]!="application/json":
            raise Failure(403,"api.submit")
        n=int(env.get("CONTENT_LENGTH") or 0)
        if path=="/api/desktop/reconnect":
            if not 0<n<=160:raise Failure(400,"api.invalid")
            with connect() as db:
                return desktop.reconnect(db,json.loads(env["wsgi.input"].read(n)),env.get("cogniva.origin","")),[]
        if path in ("/api/desktop/poll","/api/desktop/archive"):
            if not 0<n<=4000000:raise Failure(413,"api.too_long")
            with connect() as db:
                payload=json.loads(env["wsgi.input"].read(n))
                secret=env.get("HTTP_X_DEVICE","")
                if path=="/api/desktop/archive":
                    import archive
                    try:return archive.receive(db,payload,secret),[]
                    except studio.Issue as e:raise Failure(400,*e.args)
                result=desktop.poll(db,payload,secret,env.get("cogniva.origin",""))
                if payload.get("transcripts") and not result.get("waiting") and not result.get("unbound"):
                    import archive
                    result["capture"]=archive.poll(db,payload["transcripts"],secret)
                return result,[]
        if not 0<n<=(1500000 if path=="/api/site" else 540000 if path=="/api/studio/profile" else 300000):
            raise Failure(400,"api.length")
        form=json.loads(env["wsgi.input"].read(n))
        if not isinstance(form,dict) or (not path.startswith("/api/resources/") and not all(type(v) is str for v in form.values())):
            raise Failure(400,"api.format")
    if not change and path=="/api/health":
        return {"status":"ok"},[]
    origin=env.get("cogniva.origin","")
    sid=read_session(env)
    with connect() as db:
        if change and path=="/api/login":
            return login(db,form,int(time.time()),origin)
        if change and path=="/api/logout":
            db.execute("DELETE FROM sessions WHERE key=?",(sid,))
            return {},[cookie("",origin)]
        row=current(db,sid)
        if path=="/api/session" and not change:
            return {"remaining":row["remaining"],"idle_minutes":row["idle_minutes"]},[]
        if change and path in ("/api/activity","/api/idle"):
            db.execute("BEGIN IMMEDIATE")
            row=current(db,sid)
            now=int(time.time())
            if path=="/api/idle":
                if not row["started"] or form.get("minutes") not in {str(m) for m in IDLE_MINUTES}:
                    raise Failure(400,"api.idle_invalid")
                minutes=int(form["minutes"])
                db.execute("UPDATE owner SET idle_minutes=?",(minutes,))
                db.execute("UPDATE sessions SET idle_until=min(idle_until,?)",(now+minutes*60,))
            db.execute("UPDATE sessions SET idle_until=?+(SELECT idle_minutes*60 FROM owner) WHERE key=?",(now,sid))
            return current(db,sid),[]
        if not row["started"]:
            if not change and path=="/api/state":
                return {"mustChangePassword":True},[]
            if not (change and path=="/api/password"):
                raise Failure(403,"api.first_password")
        # All workspace actions have exactly one verb after their module.
        if change and path.count("/")>3:raise Failure(404,"api.page_missing")
        if path.startswith("/api/resources/"):
            action=path.rsplit("/",1)[-1]
            avatar=change and action=="upload" and env.get("HTTP_X_RESOURCE_SOURCE")=="avatar"
            if row["step"]!="home" and not (row["step"] in ("profile","check") and
                    (avatar or change and action=="list" or not change and action.isdecimal())):
                raise Failure(403,"api.not_ready")
            try:
                if not change and action.isdecimal() and path.count("/")==3:
                    name,raw=resources.content(db,int(action))
                    mime=studio.raster_type(raw)
                    download=not mime or env.get("QUERY_STRING")=="download=1"
                    disposition="attachment" if download else "inline"
                    return raw,[("Content-Disposition",disposition+"; filename*=UTF-8''"+quote(name,safe="")),
                                ("Content-Type","application/octet-stream" if download else mime)]
                if not change:raise Failure(405,"api.method")
                if action=="upload":
                    size=int(env.get("CONTENT_LENGTH") or 0)
                    name=unquote(env.get("HTTP_X_FILE_NAME",""))
                    if avatar and size>10*1024*1024:raise Failure(413,"ui.use_a_valid_jpg_png_or_webp")
                    if not 0<size<=resources.MAX_FILE:raise Failure(413,"api.length")
                    data=env["wsgi.input"].read(size)
                    if len(data)!=size:raise Failure(400,"api.length")
                    if avatar and (resources.extension(name) not in resources.AVATAR_EXTENSIONS or
                                   studio.raster_type(data) not in ("image/png","image/jpeg","image/webp")):
                        raise Failure(400,"ui.use_a_valid_jpg_png_or_webp")
                    group=None if avatar else env.get("HTTP_X_RESOURCE_GROUP")
                    return resources.upload(db,name,data,"avatar" if avatar else "upload",
                                            group=None if group is None else int(group)),[]
                result=resources.handle(db,action,form)
                if action=="list":
                    names=dict(db.execute("SELECT agent,name FROM external_members"))
                    result["refNames"]={studio.avatar_slot(key):names.get(key.split(":",1)[1]) or "Codex"
                                        for _,key in studio.member_identities(db)}
                return result,[]
            except studio.Issue as e:raise Failure(400,*e.args)
            except (TypeError,ValueError,KeyError,OverflowError):raise Failure(400,"api.invalid")
            except OSError:raise Failure(503,"api.resource_storage")
        if change and path in ("/api/site","/api/site/export"):
            try:
                if path=="/api/site/export":return public_site.download(form),[]
                zone=None
                if "zone" in form:
                    if row["step"]!="choose":raise Failure(409,"api.setup_changed")
                    zone=checked_zone(form.pop("zone"))
                previous=public_site.origin()
                site=public_site.apply(form.get("domain",""),form)
                if zone:
                    db.execute("UPDATE owner SET zone=? WHERE step='choose'",(zone,))
                if site["origin"]!=previous:
                    cloud.site_changed(db,previous,site["origin"])
                    db.execute("DELETE FROM sessions")
                    return site,[cookie("",origin)]
                return site,[]
            except public_site.Problem as exc:raise Failure(400,str(exc))
        if change and path.startswith("/api/migration/"):
            import migration
            if row["step"]!="home":raise Failure(403,"api.not_ready")
            action=path.split("/")[-1]
            if action in ("apply","export"):
                verify_owner(db,form.pop("password",""),int(time.time()),reauth=True)
                db.commit()
                current(db,sid)
            try:return migration.handle(db,STATE,sid,action,form,env),[]
            except studio.Issue as e:raise Failure(400,*e.args)
            except (KeyError,TypeError,ValueError):raise Failure(400,"api.invalid")
            except OSError:raise Failure(503,"api.operation_failed")
        if change and path.startswith("/api/plans/"):
            import plans
            try:
                if path=="/api/plans/download":
                    import parcels
                    verify_owner(db,form.get("password",""),int(time.time()),reauth=True)
                    db.commit()  # Release the login counter lock before hashing a large export.
                    return parcels.download(db,form),[]
                return plans.handle(db,path.split("/")[-1],form),[]
            except studio.Issue as e:raise Failure(400,*e.args)
            except (KeyError,TypeError,ValueError):raise Failure(400,"api.plan_input")
            except OSError:raise Failure(503,"api.plan_native")
        if change and path.startswith("/api/portal/"):
            import portal
            try:return portal.handle(db,path.split("/")[-1],form),[]
            except studio.Issue as e:raise Failure(400,*e.args)
            except (KeyError,TypeError,ValueError):raise Failure(400,"api.invalid")
            except OSError:raise Failure(503,"api.operation_failed")
        if change and (path.startswith("/api/knowledge/") or path.startswith("/api/cabinet/")):
            import knowledge,cabinet
            feature=knowledge if path.startswith("/api/knowledge/") else cabinet
            try:
                if path=="/api/knowledge/vector":
                    import vector_api
                    if form.get("action")=="change":
                        verify_owner(db,form.get("password",""),int(time.time()),reauth=True)
                        db.commit()  # Release the login counter before contacting the provider.
                        if not vector_api.GUARD.acquire(False):raise studio.Issue("api.vector_busy")
                        try:return vector_api.select(db,form),[]
                        finally:vector_api.GUARD.release()
                    return vector_api.select(db,form),[]
                if path=="/api/knowledge/sync-device" and form.get("enable")=="1":
                    verify_owner(db,form.get("password",""),int(time.time()),reauth=True)
                if path=="/api/cabinet/reveal":
                    verify_owner(db,form.get("password",""),int(time.time()),reauth=True)
                    return cabinet.reveal(form),[]
                return feature.handle(db,path.split("/")[-1],form),[]
            except studio.Issue as e:
                raise Failure(400,*e.args)
            except HTTPError as e:
                messages={403:"api.object_denied",404:"api.object_missing",409:"api.object_conflict",412:"api.object_conflict"}
                raise Failure(e.code if e.code in messages else 503,messages.get(e.code,"api.operation_failed"))
        if change and path.startswith("/api/members/"):
            try:return cloud.handle(db,path.split("/")[-1],form),[]
            except cloud.Problem as e:raise Failure(503 if str(e)=="api.member_unconfirmed" else 400,str(e))
            except Exception:raise Failure(503,"api.paperclip_read")
        if change and path.startswith("/api/codex/"):
            return desktop.handle(db,path.split("/")[-1],form),[]
        if change and path.startswith("/api/studio/"):
            action=path[12:]
            try:
                return studio.handle(db,row,action,form),[]
            except studio.Issue as e:
                raise Failure(400,*e.args)
            except Exception:
                code="api.channel_failed" if action in ("qr","qr-cancel","bind","home","unlink","deliver","notify") else "api.service"
                raise Failure(503,code) from None
        if not change and path=="/api/state":
            assistant=studio.config(db)
            site=public_site.status()
            if site and row["step"] in ("home","check") and collaboration_starting(db,site["origin"]):
                site["collaborationStarting"]=True
            return {**row,**studio.avatar_state(db),"site":site,"cloudPairingAvailable":cloud.allowed(),
                    "zones":ZONES,"desktopHash":desktop_hash(),"members":desktop.listing(db),"assistant":assistant,
                    "profileModels":studio.profile_models(assistant),"chatModels":studio.chat_models(assistant),
                    "chatOptions":studio.chat_options(assistant)},[]
        if not change and path=="/api/checks":
            result=checks()
            cfg=studio.config(db)
            if cfg.get("active"):result["assistant"]=studio.passed(cfg)
            return result,[]
        if change and path=="/api/finish":
            if not env.get("cogniva.restricted") and desktop.device(db) and not desktop.recent(desktop.device(db)):
                raise Failure(409,"api.reconnect")
            if row["step"] not in ("check","verify") or not row["zone"]:
                raise Failure(409,"api.choose")
            if not all(checks().values()) or not studio.passed(studio.config(db)):
                raise Failure(409,"api.not_ready")
        if change:
            db.execute("BEGIN IMMEDIATE")
            row=current(db,sid)
            if path=="/api/password":
                new=form.get("new","")
                if not 8<=len(new)<=256 or new.strip()!=new or new!=form.get("confirm"):
                    raise Failure(400,"api.password_length")
                owner=db.execute("SELECT * FROM owner").fetchone()
                # Initial sessions are restricted to replacing the temporary password.
                if not owner["started"]:
                    if hmac.compare_digest(encode(new,owner["salt"]),owner["digest"]):
                        raise Failure(400,"api.password_reused")
                    rotate(db,new)
                    return new_session(db,int(time.time()),origin)
                if not hmac.compare_digest(encode(form.get("old",""),owner["salt"]),owner["digest"]):
                    raise Failure(400,"api.password_wrong")
                rotate(db,new)
                return {},[cookie("",origin)]
            if path=="/api/zone":
                zone=checked_zone(form.get("zone",""))
                db.execute("UPDATE owner SET zone=?",(zone,))
                cfg=studio.config(db)
                if cfg.get("active") and zone!=row["zone"]:
                    studio.activate(db,cfg)
                    return dict(current(db,sid),assistantRev=cfg["rev"]),[]
            elif path=="/api/defer" and row["step"]=="choose" and row["zone"]:
                if studio.config(db).get("active"):raise Failure(409,"api.setup_changed")
                db.execute("UPDATE owner SET step='model'")
            elif path=="/api/back" and row["step"]=="check":
                db.execute("UPDATE owner SET step='model'")
            elif path=="/api/finish" and row["step"] in ("check","verify"):
                db.execute("UPDATE owner SET step='home'")
            elif path=="/api/sidebar":
                db.execute("UPDATE owner SET collapsed=?",(int(form.get('collapsed')=='1'),))
            else:
                raise Failure(409,"api.setup_changed")
            return current(db,sid),[]
    raise Failure(404,"api.page_missing")

def asset(name):
    return (BASE/"web"/name).read_bytes()

def entry(env,host):
    # Caddy overwrites the protocol header. Direct container health probes have no proxy headers.
    scheme=env.get("HTTP_X_COGNIVA_PROTOCOL",env.get("HTTP_X_FORWARDED_PROTO"))
    selected=public_site.origin() if public_site.ENABLED else ORIGIN
    target=urlsplit(selected)
    if not selected:
        name,sep,number=host.partition(":")
        if name not in ("127.0.0.1","localhost") or (sep and not (number.isdecimal() and 0<int(number)<65536)):
            raise Failure(403,"api.host")
        return "http://"+host,None
    if not scheme and "HTTP_X_COGNIVA_PROTOCOL" not in env:
        if env["PATH_INFO"]=="/api/health" and host==urlsplit(ORIGIN).netloc:
            return ORIGIN,None
        scheme=target.scheme
    if scheme not in ("http","https"):raise Failure(403,"api.host")
    if public_site.ENABLED:
        number=public_site.port(scheme,selected)
        allowed=(public_site.BASE,target.hostname)
    else:
        number=target.port or (443 if scheme=="https" else 80)
        allowed=(target.hostname,)
    for name in allowed:
        candidate=public_site.address(name,scheme,number)
        if host.lower() in (urlsplit(candidate).netloc,name+":"+str(number)):
            return candidate,selected if scheme!=target.scheme else None
    raise Failure(403,"api.host")

def app(env,start):
    path=env["PATH_INFO"]
    headers=[("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),
             ("Referrer-Policy","same-origin"),("Content-Security-Policy",
              "default-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")]
    status=200
    lang=i18n.language(env)
    headers.extend([("Content-Language",lang),("Vary","Accept-Language")])
    kind="application/json; charset=utf-8"
    try:
        host=env.get("HTTP_HOST","")
        if host=="web:8080" and ("HTTP_X_COGNIVA_PROTOCOL" in env or "HTTP_X_FORWARDED_PROTO" in env):
            raise Failure(403,"api.host")
        if host=="web:8080" and path=="/internal/knowledge/v1/embeddings":
            import vector_api
            return vector_api.relay(env,start,connect)
        if host=="web:8080" and path=="/internal/knowledge/v1/chat/completions":
            import knowledge
            return knowledge.inference(env,start,connect)
        if host=="web:8080" and path=="/internal/learning/channel":
            import autolearn
            return autolearn.channel_gateway(env,start,connect)
        if host=="web:8080" and path=="/internal/workbench/mcp":
            import workspace_status
            return workspace_status.upstream(env,start,connect)
        if host=="web:8080" and path.startswith("/internal/team/"):
            import team
            return team.upstream(env,start,connect)
        if path=="/internal/member-access" and host=="web:8080":
            # Caddy forwards the original host even though the internal Host is web:8080.
            source=env.get("HTTP_X_FORWARDED_HOST","").lower()
            target=urlsplit(public_site.origin())
            current=not source or source in (target.netloc,f"{target.hostname}:{target.port or 443}")
            start("204 No Content" if public_site.secure() and current else "403 Forbidden",headers)
            return [b""]
        if path=="/internal/certificate" and host=="web:8080":
            name=parse_qs(env.get("QUERY_STRING","")).get("domain",[""])[0]
            # Only DNS names use on-demand TLS. IPs have a separate short-lived issuer.
            allowed=public_site.valid(name) and public_site.authorized(name)
            start("200 OK" if allowed else "403 Forbidden",headers)
            return [b""]
        if host=="web:8080" and path=="/api/desktop/hermes" and env["REQUEST_METHOD"]=="POST":
            from locker import desktop_key
            if not hmac.compare_digest(env.get("HTTP_X_ASSISTANT",""),desktop_key()):
                raise Failure(403,"api.unauthorized")
            size=int(env.get("CONTENT_LENGTH") or 0)
            if not 0<size<100000:raise Failure(400,"api.invalid")
            args=json.loads(env["wsgi.input"].read(size))
            with connect() as db:
                action=args.pop("action","")
                if action=="cron_fire":
                    import plans
                    try:data=plans.fire(db,args.get("ref",""))
                    except studio.Issue:raise Failure(409,"api.plan_proof")
                elif action in ("dots_list","dots_send","dots_read","grok_list","grok_send","grok_read"):
                    try:data=cloud.for_assistant(db,action,args)
                    except cloud.Problem as exc:raise Failure(400,str(exc))
                else:data=desktop.handle(db,action,args,"hermes")
            start("200 OK",headers)
            return [json.dumps(data,ensure_ascii=False).encode()]
        if host=="web:8080" and path=="/api/desktop/wake" and env["REQUEST_METHOD"] in ("HEAD","POST"):
            if env["REQUEST_METHOD"]=="POST":
                with connect() as db:desktop.wake(db,env.get("HTTP_X_PAPERCLIP_RUN_ID",""))
            start("200 OK",headers)
            return [b""]
        expected,redirect=entry(env,host)
        if redirect:
            # Never replay POST data or carry a secret query across a protocol switch.
            start("303 See Other",headers+[("Location",redirect+"/")])
            return [b""]
        env["cogniva.origin"]=expected
        restricted=public_site.ENABLED and expected.startswith("http://")
        env["cogniva.restricted"]=restricted
        if public_site.ENABLED and path.startswith("/api/desktop/") and expected!=public_site.origin():
            raise Failure(403,"api.unauthorized")
        if restricted and (path.startswith("/api/desktop/") or
                path.startswith("/api/codex/") and path not in ("/api/codex/status","/api/codex/forget")):
            raise Failure(403,"api.unauthorized")
        if path.startswith("/api/desktop/memory/"):
            import codex_memory
            return codex_memory.gateway(env,start,connect)
        if path=="/api/desktop/tools":
            import team
            return team.desktop_gateway(env,start,connect)
        if env.get("HTTP_ORIGIN",expected)!=expected:
            raise Failure(403,"api.origin")
        if path=="/locales.js" and env["REQUEST_METHOD"]=="GET":
            payload=i18n.bundle()
            kind="text/javascript; charset=utf-8"
        elif path=="/cogniva-codex.exe" and env["REQUEST_METHOD"]=="GET" and (BASE/"desktop/cogniva-codex.exe").is_file():
            payload=(BASE/"desktop/cogniva-codex.exe").read_bytes()
            kind="application/octet-stream"
        elif path in studio.AVATARS and env["REQUEST_METHOD"]=="GET" and (BASE/"web"/path[1:]).is_file():
            payload,kind=asset(path[1:]),"image/svg+xml"
        elif path in ASSETS and env["REQUEST_METHOD"]=="GET":
            file,kind=ASSETS[path]
            payload=asset(file)
        else:
            result,extra=api(env,path)
            headers.extend(extra)
            if isinstance(result,bytes):
                start("200 OK",headers)
                return [result]
            if path in ('/api/plans/download','/api/migration/export'):
                start('200 OK',headers+result.headers)
                return result
            payload=json.dumps(i18n.present(lang,path,result),ensure_ascii=False).encode()
    except desktop.Problem as e:
        status,payload=409,i18n.failure(lang,str(e))
    except Failure as e:
        status=e.status
        payload=i18n.failure(lang,e.message,e.params)
    except (ValueError,UnicodeError):
        status,payload=400,i18n.failure(lang,"api.invalid")
    except Exception:
        status,payload=503,i18n.failure(lang,"api.service")
    start(f"{status} {HTTPStatus(status).phrase}",headers+[("Content-Type",kind)])
    return [payload]

if __name__=="__main__":
    os.umask(0o077)
    action=sys.argv[1]
    if action=="init":
        initialize(sys.stdin.readline().strip())
    elif action=="verify-initial":
        candidate=sys.stdin.readline().rstrip("\r\n")
        with connect() as db:
            owner=db.execute("SELECT * FROM owner").fetchone()
            valid=not owner["started"] and hmac.compare_digest(encode(candidate,owner["salt"]),owner["digest"])
            print("initial" if valid else "configured")
    elif action=="reset":
        password=sys.stdin.readline().rstrip("\r\n")
        if not 8<=len(password)<=256:
            raise SystemExit(2)
        with connect() as db:
            owner=db.execute("SELECT * FROM owner").fetchone()
            if not owner["started"] and hmac.compare_digest(encode(password,owner["salt"]),owner["digest"]):
                raise SystemExit(i18n.text("zh-CN","api.password_reused"))
            rotate(db,password)
    elif action=="check":
        print(json.dumps(checks()))
    elif action=="serve":
        from waitress import serve
        resources.root_for("local")
        with connect() as db:
            session_schema(db)
            studio.dbinit(db)
            desktop.init(db)
            cloud.link_schema(db)
        import plans
        cloud.watch_results(connect)
        plans.launch(connect)
        import retention
        retention.launch(connect)
        import autolearn
        autolearn.launch(connect)
        serve(app,host="0.0.0.0",port=8080,threads=6,max_request_body_size=resources.MAX_FILE,
              max_request_header_size=16384,expose_tracebacks=False)

