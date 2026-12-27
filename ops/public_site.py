"""A verified public hostname shared by the web and Paperclip containers."""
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
    return {"address":BASE,"domain":active()} if ENABLED else None

def authorized(name):
    return ENABLED and bool(name) and name in (BASE,active(),pending)

def resolve(host):
    return {addr[4][0] for addr in socket.getaddrinfo(host,443,socket.AF_INET,socket.SOCK_STREAM)}

def verify(name):
    # Use only the private ingress for the TLS handshake. The public CA checks ownership.
    ctx=ssl.create_default_context()
    with socket.create_connection(("ingress",443),timeout=6) as sock:
        sock.settimeout(65)
        with ctx.wrap_socket(sock,server_hostname=name):
            pass

def apply(raw):
    global pending
    name=raw.strip().lower()
    if not ENABLED or not valid(name):raise Problem("api.domain_invalid")
    if not LOCK.acquire(blocking=False):raise Problem("api.domain_busy")
    try:
        try:
            expected=resolve(BASE)
            if len(expected)!=1 or resolve(name)!=expected or not all(ipaddress.ip_address(ip).is_global for ip in expected):
                raise Problem("api.domain_dns")
        except OSError:raise Problem("api.domain_dns") from None
        pending=name
        try:verify(name)
        except OSError:raise Problem("api.domain_tls") from None
        if name!=active():
            tmp=ROOT/"domain.new"
            tmp.write_text(name,"ascii")
            tmp.chmod(0o644)
            tmp.replace(ROOT/"domain")
        return status()
    finally:
        pending=""
        LOCK.release()
