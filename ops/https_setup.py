"""Private Unix-socket worker. No network, public listener, Docker socket or owner DB."""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

from tls_import import DOMAIN, Problem, expiry, export, fingerprint, is_ip, normalize, require

BASE = os.getenv("SITE_DOMAIN", "")
CUSTOM = Path("/data/custom")
MANAGED = Path("/data/caddy/certificates")
API = Path("/certificate-api/domain.sock")
SITE = Path("/site/domain")
TEMPLATE = Path("/etc/caddy/Caddyfile")


IP_AUTO = "import ip-auto\n"


def configuration(snippet, primary, previous=None):
    body = TEMPLATE.read_text()
    if primary == "ip":
        return body.replace("import /data/custom/*.ip", snippet or IP_AUTO)
    # Retain the outgoing domain during a different domain's trial handshake.
    slots = {primary: snippet}
    if previous:
        text, base = previous
        slots[base] = text + slots.get(base, "")
    body = body.replace("import /data/custom/*.base", slots.get(True, ""))
    return body.replace("import /data/custom/*.caddy", slots.get(False, ""))


def caddy_post(path, body, content_type):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(12)
        sock.connect("/data/admin.sock")
        conn = http.client.HTTPConnection("localhost")
        conn.sock = sock
        conn.request("POST", path, body, {"Content-Type": content_type, "Cache-Control": "must-revalidate"})
        with conn.getresponse() as response:
            require(response.status == 200, "api.domain_tls")
            return response.read()


def reload_caddy(snippet, primary, previous=None):
    # Let ingress expand its own environment and imports, including the other site's file.
    body = configuration(snippet, primary, previous)
    config = json.loads(caddy_post("/adapt", body.encode(), "text/caddyfile")).get("result")
    require(isinstance(config, dict) and "apps" in config, "api.domain_tls")
    apps = config["apps"]
    # Caddyfile's positional cert0, cert1 ... can be reused while a previous
    # leaf is still cached. Each import has its own immutable material path.
    tags = {}
    for item in apps.get("tls", {}).get("certificates", {}).get("load_files", []):
        stable = "cogniva-" + hashlib.sha256(item["certificate"].encode()).hexdigest()
        for tag in item.get("tags", []):
            require(tags.setdefault(tag, stable) == stable, "api.domain_tls")
        if item.get("tags"):
            item["tags"] = [stable]
    for server in apps["http"]["servers"].values():
        for policy in server.get("tls_connection_policies", []):
            selection = policy.get("certificate_selection", {})
            for key in ("any_tag", "all_tags"):
                if key in selection:
                    selection[key] = [tags.get(tag, tag) for tag in selection[key]]
    caddy_post("/load", json.dumps(config).encode(), "application/json")


def current(ip=False):
    if ip:
        path = CUSTOM / "site.ip"
        text = path.read_text("utf8") if path.exists() else IP_AUTO
        return ("" if text.strip() == IP_AUTO.strip() else text), "ip"
    for path in (CUSTOM / "site.base", CUSTOM / "site.caddy"):
        if path.exists():
            return path.read_text("utf8"), path.suffix == ".base"
    return "", False


def imported(name, folder):
    line = f"tls {folder}/chain.crt {folder}/private.key"
    if name != BASE:
        line = f"https://{name} {{\n    {line}\n    import workspace\n}}"
    return f"# {name}\n{line}\n", "ip" if is_ip(name) else name == BASE


def automatic(name):
    if is_ip(name):return "", "ip"
    if name==BASE:return "", False
    # An explicit site lets Caddy maintain the selected domain without
    # waiting for a client handshake. Only imports contain a tls file pair.
    return f"# {name}\nhttps://{name} {{\n    import managed-domain\n    import workspace\n}}\n", False


def material(name, digest=None):
    snippet, _ = current(is_ip(name))
    custom = snippet.startswith(f"# {name}\n") and "tls " in snippet
    if custom:
        folder = Path(snippet.split("tls ", 1)[1].split()[0]).parent
        chain = (folder / "chain.crt").read_bytes()
        require(not digest or digest == fingerprint(chain), "api.cert_unavailable")
        return chain, (folder / "private.key").read_bytes(), True
    return managed(name, digest)


def send(stream, **data):
    stream.write(json.dumps(data).encode() + b"\n")
    stream.flush()


def persist(snippet, primary):
    # Exact file names are owned by this worker. Never put staging files in a Caddy glob.
    if primary == "ip":
        target = CUSTOM / "site.ip"
        snippet = snippet or IP_AUTO
    else:
        target = CUSTOM / ("site.base" if primary else "site.caddy")
    if snippet:
        tmp = CUSTOM / "next"
        tmp.write_text(snippet, "utf8")
        tmp.replace(target)
    if primary == "ip":
        return
    for path in (CUSTOM / "site.base", CUSTOM / "site.caddy"):
        if path != target or not snippet:
            path.unlink(missing_ok=True)


def discard(snippet):
    if "tls " in snippet:
        folder = Path(snippet.split("tls ", 1)[1].split()[0]).parent
        if folder.parent == CUSTOM:
            try:
                cleanup(folder)
            except OSError:
                pass


def recover():
    # /site/domain is the commit decision if the web peer vanished before acknowledgement.
    journal = CUSTOM / "switch.json"
    if not journal.exists():
        return
    name, old, candidate = json.loads(journal.read_text("utf8"))
    try:
        active = SITE.read_text("ascii").strip()
    except FileNotFoundError:
        active = BASE
    if "://" in active:
        origin = urlsplit(active)
        active = origin.hostname if origin.scheme == "https" else None
    # A same-host rotation needs no domain write. Only keep a completely published snippet.
    committed = active == name and current(is_ip(name)) == tuple(candidate)
    chosen, unused = (candidate, old) if committed else (old, candidate)
    persist(*chosen)
    reload_caddy(*chosen)
    journal.unlink()
    discard(unused[0])


def handle(stream):
    recover()
    request = json.loads(stream.readline(2000000))
    name = request["domain"]
    ip = is_ip(name)
    require((ip and name == BASE) or (len(name) <= 253 and DOMAIN.fullmatch(name)), "api.domain_invalid")
    action = request["action"]
    if action in ("info", "export"):
        chain, key, custom = material(name, request.get("digest"))
        if action == "info":
            return dict(manual=custom, expires=expiry(chain))
        require(request.get("digest"), "api.cert_unavailable")
        return dict(files=export(chain, key, request["format"], request.get("password", "")))
    require(action in ("auto", "import"))
    old = current(ip)
    candidate = automatic(name)
    preserve = not ip and old[0] and not old[0].startswith(f"# {name}\n")
    folder = None
    journal = CUSTOM / "switch.json"
    try:
        if action == "import":
            files = [base64.b64decode(f, validate=True) for f in request["files"]]
            chain, key = normalize(name, files, request.get("password", ""))
            folder = Path(tempfile.mkdtemp(dir=CUSTOM))
            (folder / "chain.crt").write_bytes(chain)
            (folder / "private.key").write_bytes(key)
            candidate = imported(name, folder)
        if old != candidate:
            tmp = CUSTOM / "switch.tmp"
            tmp.write_text(json.dumps([name, old, candidate]), "utf8")
            tmp.replace(journal)
            folder = None  # The journal owns cleanup from here.
            if preserve:
                reload_caddy(*candidate, previous=old)
            else:
                reload_caddy(*candidate)
        elif action == "auto" and not any(MANAGED.glob(f"*/{name}/{name}.crt")):
            # An explicit retry after initial issuance failed should not wait for backoff.
            reload_caddy(*candidate)
        send(stream, verify=True)
        digest = stream.readline(66).strip().decode("ascii")
        require(len(digest) == 64, "api.domain_tls")
        if action == "import":
            require(digest == fingerprint(chain), "api.domain_tls")
        else:
            chain, key, _ = managed(name, digest)
        result = dict(manual=action == "import", expires=expiry(chain))
        if old != candidate:
            persist(*candidate)
        send(stream, publish=True)
        require(stream.readline(16) == b"committed\n", "api.domain_tls")
        if old != candidate:
            if preserve:
                reload_caddy(*candidate)
            journal.unlink()
            discard(old[0])
        return result
    finally:
        if journal.exists():
            recover()
        if folder:
            cleanup(folder)


def managed(name, digest):
    paths = list(MANAGED.glob(f"*/{name}/{name}.crt"))
    require(digest or len(paths) == 1, "api.cert_unavailable")
    for path in paths:
        chain = path.read_bytes()
        if not digest or fingerprint(chain) == digest:
            return chain, path.with_suffix(".key").read_bytes(), False
    raise Problem("api.cert_unavailable")


def cleanup(folder):
    for filename in ("chain.crt", "private.key"):
        (folder / filename).unlink(missing_ok=True)
    folder.rmdir()


def restore_automatic_domain():
    # Pre-upgrade automatic domains used only the on-demand catch-all.
    # Leave existing slots (in particular manual key pairs) untouched.
    if current()[0] or not SITE.is_file():
        return
    name = SITE.read_text("ascii").strip()
    if name.startswith("https://"):
        name = urlsplit(name).hostname or ""
    if name == BASE or len(name)>253 or not DOMAIN.fullmatch(name):
        return
    candidate = automatic(name)
    reload_caddy(*candidate)
    persist(*candidate)


def serve():
    os.umask(0o077)
    CUSTOM.mkdir(exist_ok=True)
    while (CUSTOM / "switch.json").exists():
        try:
            recover()
        except (Problem, OSError, http.client.HTTPException):
            time.sleep(1)  # Ingress may still be starting.
    for attempt in range(10):
        try:
            restore_automatic_domain()
            break
        except (Problem, OSError, ValueError, http.client.HTTPException):
            if attempt==9:
                print("Automatic domain configuration pending. Check ingress and save HTTPS again.",flush=True)
            else:
                time.sleep(1)
    API.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(API))
        os.chown(API, 10001, 10001)
        server.listen(4)
        while True:
            conn, _ = server.accept()
            serve_client(conn)


def serve_client(conn):
    # The peer may close during verification. Buffered stream.close can retry
    # an earlier failed flush, so the exception boundary includes both exits.
    try:
        with conn, conn.makefile("rwb") as stream:
            conn.settimeout(90)
            try:
                reply = handle(stream)
            except Problem as exc:
                reply = dict(error=str(exc))
            except (KeyError, ValueError, TypeError, RecursionError, OSError, subprocess.SubprocessError, http.client.HTTPException):
                reply = dict(error="api.domain_tls")
            send(stream, **reply)
    except OSError:
        pass


if __name__ == "__main__":
    serve()
