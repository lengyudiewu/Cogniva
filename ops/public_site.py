"""A verified public hostname shared by the web and Paperclip containers."""
import hashlib
import json
import ipaddress
import os
import re
import socket
import ssl
import threading
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path("/site")
BASE=urlsplit(os.getenv("PUBLIC_ORIGIN","")).hostname or ""
ENABLED=os.getenv("COGNIVA_SITE")=="1" and bool(BASE)
LOCK=threading.Lock()
pending=""
API=Path("/certificate-api/domain.sock")

class Problem(Exception): pass

def valid(name):
    return len(name)<=253 and re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",name) is not None

def active():
    if not ENABLED:return ""
    try:name=(ROOT/"domain").read_text("ascii").strip()
    except FileNotFoundError:name=""
    if valid(name):return name
    return BASE if valid(BASE) else ""

def status():
    if not ENABLED:return None
    name=active()
    result={"address":BASE,"domain":name}
    if name and API.exists() and not LOCK.locked():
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

def publish(name):
    if name!=active():
        tmp=ROOT/"domain.new"
        tmp.write_text(name,"ascii")
        tmp.chmod(0o644)
        tmp.replace(ROOT/"domain")

def exchange(name,action,**options):
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(2 if action=="info" else 90)
            sock.connect(str(API))
            with sock.makefile("rwb") as stream:
                stream.write(json.dumps(dict(options,domain=name,action=action)).encode()+b"\n")
                stream.flush()
                reply=json.loads(stream.readline(2000000))
                if reply.get("verify"):
                    stream.write(verify(name).encode()+b"\n")
                    stream.flush()
                    reply=json.loads(stream.readline(2000000))
                if reply.get("publish"):
                    publish(name)
                    stream.write(b"committed\n")
                    stream.flush()
                    reply=json.loads(stream.readline(2000000))
                if "error" in reply:raise Problem(reply["error"])
                return reply
    except (OSError,ValueError):raise Problem("api.domain_tls") from None

def download(form):
    if not LOCK.acquire(blocking=False):raise Problem("api.domain_busy")
    try:
        name=active()
        if not name or name!=form.get("domain"):raise Problem("api.domain_invalid")
        try:digest=verify(name)
        except OSError:raise Problem("api.domain_tls") from None
        return exchange(name,"export",digest=digest,format=form.get("format","pem"),password=form.get("password",""))
    finally:LOCK.release()

def apply(raw,form=None):
    global pending
    name=raw.strip().lower()
    if not ENABLED or not valid(name):raise Problem("api.domain_invalid")
    if not LOCK.acquire(blocking=False):raise Problem("api.domain_busy")
    try:
        try:
            expected=resolve(BASE)
            if len(expected)!=1 or resolve(name)!=expected or not all(ipaddress.IPv4Address(ip).is_global for ip in expected):
                raise Problem("api.domain_dns")
        except (OSError,ValueError):raise Problem("api.domain_dns") from None
        pending=name
        result=None
        if form is None:
            try:verify(name)
            except OSError:raise Problem("api.domain_tls") from None
        else:
            mode=form.get("mode","keep" if name==active() else "auto")
            if mode=="import":
                try:files=json.loads(form.get("files","[]"))
                except ValueError:raise Problem("api.cert_format") from None
                if type(files)!=list or not 0<len(files)<=12 or not all(type(f)==str for f in files):
                    raise Problem("api.cert_format")
                result=exchange(name,mode,files=files,password=form.get("password",""))
            elif mode=="keep" and name==active():
                try:result=exchange(name,"info",digest=verify(name))
                except OSError:raise Problem("api.domain_tls") from None
            elif mode=="auto":
                result=exchange(name,mode)
            else:raise Problem("api.cert_format")
        if form is None:publish(name)
        response=status()
        if result:response["certificate"]=result
        return response
    finally:
        pending=""
        LOCK.release()
