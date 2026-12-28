"""A verified public hostname shared by the web and Paperclip containers."""
import hashlib
import json
import ipaddress
import os
import re
import socket
import ssl
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path("/site")
ORIGIN=os.getenv("PUBLIC_ORIGIN","").rstrip("/")
BASE=urlsplit(ORIGIN).hostname or ""
ENABLED=os.getenv("COGNIVA_SITE")=="1" and bool(BASE)
LOCK=threading.Lock()
pending=""
API=Path("/certificate-api/domain.sock")

class Problem(Exception): pass

def valid(name):
    return len(name)<=253 and re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",name) is not None

def port(scheme,selected=""):
    default=443 if scheme=="https" else 80
    configured=os.getenv("COGNIVA_"+scheme.upper()+"_PORT")
    if configured:
        number=int(configured)
        if not 1<=number<=65535:raise ValueError("Invalid site port")
        return number
    for url in (selected,ORIGIN):
        parts=urlsplit(url)
        if parts.scheme==scheme:return parts.port or default
    return default

def address(name,scheme,number):
    suffix="" if number==(443 if scheme=="https" else 80) else ":"+str(number)
    return scheme+"://"+name+suffix

def origin():
    if not ENABLED:return ORIGIN
    try:value=(ROOT/"domain").read_text("ascii").strip()
    except FileNotFoundError:value=""
    if valid(value):return address(value,"https",port("https"))
    # Only accept a complete workspace address. Never infer HTTP from a corrupt file.
    try:
        parsed=urlsplit(value)
        name,scheme=parsed.hostname,parsed.scheme
        if name and (name==BASE or valid(name)) and scheme in ("http","https"):
            number=parsed.port or (443 if scheme=="https" else 80)
            if value==address(name,scheme,number):
                return address(name,scheme,port(scheme,value))
    except ValueError:pass
    scheme=urlsplit(ORIGIN).scheme or "https"
    return address(BASE,scheme,port(scheme))

def secure():
    return origin().startswith("https://")

def active():
    if not ENABLED:return ""
    name=urlsplit(origin()).hostname
    return name if valid(name) else ""

def status():
    if not ENABLED:return None
    selected=origin()
    parts=urlsplit(selected)
    name=parts.hostname
    result=dict(address=BASE,domain=name if valid(name) else "",origin=selected,https=parts.scheme=="https",
                httpPort=port("http",selected),httpsPort=port("https",selected),
                ipOrigin=address(BASE,parts.scheme,port(parts.scheme,selected)))
    if result["https"] and API.exists() and not LOCK.locked():
        try:result["certificate"]=exchange(name,"info")
        except Problem:pass
    return result

def authorized(name):
    return ENABLED and bool(name) and name in (BASE,active(),pending)

def resolve(host):
    # Every published address must reach this server. A stray AAAA can break
    # both ACME validation and browser access even when the A record is right.
    return {addr[4][0] for addr in socket.getaddrinfo(host,443,socket.AF_UNSPEC,socket.SOCK_STREAM)}

def verify(name):
    # Use only the private ingress for the TLS handshake. The public CA checks ownership.
    ctx=ssl.create_default_context()
    with socket.create_connection(("ingress",443),timeout=6) as sock:
        sock.settimeout(65)
        with ctx.wrap_socket(sock,server_hostname=name) as secure:
            return hashlib.sha256(secure.getpeercert(binary_form=True)).hexdigest()

def publish(name,scheme="https"):
    value=address(name,scheme,port(scheme,origin()))
    target=ROOT/"domain"
    # An explicit save also upgrades a legacy bare name and records an accepted default.
    if target.exists() and target.read_text("ascii")==value:return
    tmp=ROOT/"domain.new"
    tmp.write_text(value,"ascii")
    tmp.chmod(0o644)
    tmp.replace(target)

def initial_http():
    # Only invoked by the installer for a fresh IP install. Never replace a saved choice.
    if not ENABLED or valid(BASE):raise Problem("api.domain_invalid")
    ipaddress.IPv4Address(BASE)
    target=ROOT/"domain"
    if not target.exists():
        tmp=ROOT/"initial-http.new"
        tmp.write_text(address(BASE,"http",port("http")),"ascii")
        tmp.chmod(0o644)
        try:os.link(tmp,target)
        except FileExistsError:pass
        finally:tmp.unlink()
    return origin()

def exchange(name,action,**options):
    committed=False
    same_site_proof=False
    digest=None
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(2 if action=="info" else 90)
            sock.connect(str(API))
            with sock.makefile("rwb") as stream:
                stream.write(json.dumps(dict(options,domain=name,action=action)).encode()+b"\n")
                stream.flush()
                def receive():
                    reply=json.loads(stream.readline(2000000))
                    if not isinstance(reply,dict):raise Problem("api.domain_tls")
                    return reply
                reply=receive()
                if reply.get("verify"):
                    # Both explicit DNS sites and IP addresses acquire certificates asynchronously.
                    waiting=action=="auto"
                    deadline=time.monotonic()+45
                    while True:
                        try:
                            digest=verify(name)
                            break
                        except ssl.SSLError:
                            if not waiting or time.monotonic()>=deadline:raise
                            time.sleep(1)
                    # A lost publish request can still leave a same-host
                    # certificate active when the worker recovers its journal.
                    same_site_proof=action in ("auto","import") and secure() and (active() or BASE)==name
                    stream.write(digest.encode()+b"\n")
                    stream.flush()
                    reply=receive()
                if reply.get("publish"):
                    if not digest or action not in ("auto","import"):raise Problem("api.domain_tls")
                    publish(name)
                    committed=True
                    stream.write(b"committed\n")
                    stream.flush()
                    reply=receive()
                if "error" in reply:
                    same_site_proof=False
                    raise Problem(reply["error"])
                if committed and not {"manual","expires"}<=reply.keys():raise Problem("api.domain_tls")
                return reply
    except (OSError,ValueError,Problem) as exc:
        if not committed and not same_site_proof:
            if isinstance(exc,Problem):raise
            raise Problem("api.domain_tls") from None
    # The worker recovers its journal before answering info. Never replay
    # an import or request another certificate after publishing the site.
    try:
        if secure() and (active() or BASE)==name and verify(name)==digest:
            info=exchange(name,"info",digest=digest)
            if info.get("manual") is (action=="import") and "expires" in info:return info
    except (Problem,OSError,ValueError):
        pass
    return {"verificationPending":True}

def download(form):
    if not LOCK.acquire(blocking=False):raise Problem("api.domain_busy")
    try:
        name=active() or BASE
        if not ENABLED or not secure() or name!=(form.get("domain") or BASE):raise Problem("api.domain_invalid")
        try:digest=verify(name)
        except OSError:raise Problem("api.domain_tls") from None
        return exchange(name,"export",digest=digest,format=form.get("format","pem"),password=form.get("password",""))
    finally:LOCK.release()

def apply(raw,form=None):
    global pending
    name=raw.strip().lower() or BASE
    https=(form or {}).get("https","1")
    if not ENABLED or (name!=BASE and not valid(name)) or https not in ("0","1"):
        raise Problem("api.domain_invalid")
    if not LOCK.acquire(blocking=False):raise Problem("api.domain_busy")
    try:
        if name!=BASE:
            try:
                expected=resolve(BASE)
                if len(expected)!=1 or resolve(name)!=expected or not all(ipaddress.IPv4Address(ip).is_global for ip in expected):
                    raise Problem("api.domain_dns")
            except (OSError,ValueError):raise Problem("api.domain_dns") from None
        if https=="0":
            publish(name,"http")
            return status()
        pending=name
        result=None
        if form is None:
            try:verify(name)
            except OSError:raise Problem("api.domain_tls") from None
        else:
            mode=form.get("mode","keep" if secure() and name==(active() or BASE) else "auto")
            if mode=="import":
                try:files=json.loads(form.get("files","[]"))
                except ValueError:raise Problem("api.cert_format") from None
                if type(files)!=list or not 0<len(files)<=12 or not all(type(f)==str for f in files):
                    raise Problem("api.cert_format")
                result=exchange(name,mode,files=files,password=form.get("password",""))
            elif mode=="keep" and name in (active(),BASE):
                try:
                    result=exchange(name,"info",digest=verify(name))
                    publish(name)
                except OSError:raise Problem("api.domain_tls") from None
            elif mode=="auto":
                result=exchange(name,mode)
            else:raise Problem("api.cert_format")
        if form is None:publish(name)
        response=status()
        if result and result.get("verificationPending"):response["verificationPending"]=True
        elif result:response["certificate"]=result
        return response
    except OSError:raise Problem("api.domain_tls") from None
    finally:
        pending=""
        LOCK.release()

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["origin"]:print(origin())
    elif sys.argv[1:]==["initial-http"]:print(initial_http())
    else:raise SystemExit(2)
