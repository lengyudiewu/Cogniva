"""Owner-only staging for portable content and the separate encrypted vault."""
from contextlib import nullcontext
import json
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import threading
import time
import zipfile
import zlib

import archive
import plans
from studio import Issue, ensure

CHUNK = 2 * 1024 * 1024
# The web service runs a single process with a Waitress thread pool. Keep preview approvals
# in this process only. Actual progress belongs to the native stores.
LOCK = threading.Lock()
uploads = {}
cleanup = None


def discard(sid):
    item = uploads.pop(sid, None)
    if item:
        item["path"].unlink(missing_ok=True)


def expire():
    with LOCK:
        for sid, item in list(uploads.items()):
            if time.monotonic() - item["seen"] >= 3600:
                discard(sid)
        if uploads:
            schedule_cleanup()


def schedule_cleanup():
    global cleanup
    cleanup = threading.Timer(600, expire)
    cleanup.daemon = True
    cleanup.start()


def begin(folder, sid, data):
    kind, size = data["kind"], int(data["size"])
    ensure(kind in ("content", "safe") and size > 0, "api.invalid")
    ensure(sid not in uploads, "api.migration_pending")
    if kind == "safe":
        import migration_safe
        ensure(size <= migration_safe.LIMIT, "api.migration_safe_size")
    if not uploads:
        # Remove orphaned staging files after an unclean server restart.
        for path in folder.glob("*.part"):
            if re.fullmatch("[a-f0-9]{32}", path.stem):
                path.unlink()
    if not cleanup or not cleanup.is_alive():
        schedule_cleanup()
    ensure(size <= shutil.disk_usage(folder).free, "api.migration_space")
    uid = secrets.token_hex(16)
    path = folder / (uid + ".part")
    path.touch(mode=0o600, exist_ok=False)
    uploads[sid] = dict(id=uid, kind=kind, size=size, path=path, seen=time.monotonic())


def inspect_content(path):
    with zipfile.ZipFile(path) as bundle:
        ensure(all(not entry.flag_bits & 1 for entry in bundle.infolist()), "api.backup_corrupt")
        names = bundle.namelist()
        ensure(len(names) == len(set(names)) and "manifest.json" in names, "api.backup_corrupt")
        info = bundle.getinfo("manifest.json")
        ensure(info.file_size <= 8 * 1024 * 1024, "api.backup_corrupt")
        meta = json.loads(bundle.read(info))
        ensure(isinstance(meta, dict) and meta.get("format") == "cogniva-content-1"
               and isinstance(meta.get("packages"), list), "api.backup_corrupt")
        scopes = meta.get("scopes")
        ensure(isinstance(scopes, list) and scopes and all(s in plans.SCOPES for s in scopes)
               and len(scopes) == len(set(scopes)), "api.backup_corrupt")
        return meta


def append(sid, item, env):
    size = int(env["CONTENT_LENGTH"])
    offset = item["path"].stat().st_size
    ensure(int(env["HTTP_X_OFFSET"]) == offset and 0 < size <= CHUNK
           and offset + size <= item["size"], "api.migration_offset")
    block = env["wsgi.input"].read(size)
    ensure(len(block) == size, "api.length")
    with item["path"].open("ab") as out:
        out.write(block)
    if offset + size == item["size"] and item["kind"] == "content":
        try:
            item["meta"] = inspect_content(item["path"])
        except Exception:
            discard(sid)
            raise


def run(db, item, data, apply, writing=lambda: None):
    ensure(data.get("policy", "skip") == "skip", "api.invalid")
    path = item["path"]
    ensure(path.stat().st_size == item["size"], "api.migration_offset")
    if item["kind"] == "safe":
        ensure(data.get("passphrase") and not data.get("scopes"), "api.invalid")
        import migration_safe
        return migration_safe.run(db, path, data["passphrase"], apply=apply, writing=writing)

    meta = item["meta"]
    scopes = data["scopes"].split(",")
    ensure(not data.get("passphrase") and set(scopes) <= set(meta["scopes"])
           and len(scopes) == len(set(scopes)), "api.migration_scope")
    import migration_ov, migration_local
    result = dict(added=0, skipped=0, conflicts=0, items=[], warnings=[])
    redirects = {}
    with zipfile.ZipFile(path) as bundle:
        migration_local.check_ready(bundle, scopes, meta)
        if not apply:
            ensure(bundle.testzip() is None, "api.backup_corrupt")
        plan = migration_local.prepare_sources(bundle, meta, scopes)
        for module, args in ((migration_ov, dict(groups=plan[0])), (migration_local, dict(plan=plan))):
            part = module.run(db, bundle, meta, scopes, apply=apply, policy="skip",
                              redirects=redirects, writing=writing, **args)
            for key in ("added", "skipped", "conflicts"):
                result[key] += part[key]
            result["items"] = (result["items"] + part["items"])[:20]
            if "resourceFiles" in part:
                result["resourceFiles"] = part["resourceFiles"]
            result["warnings"].extend(part["warnings"])
    result["warnings"] = list(dict.fromkeys(result["warnings"]))
    return result


def export_safe(db, folder, password):
    import migration_safe, parcels
    ensure(password, "api.invalid")
    class VaultDownload(parcels.Download):
        def close(self):
            super().close()
            temp.cleanup()

    temp = tempfile.TemporaryDirectory(dir=folder)
    try:
        path = Path(temp.name) / "vault"
        migration_safe.export(db, path, password)
        size = path.stat().st_size
        ensure(size, "api.backup_corrupt")
        # Use the native chunked response. Close before removing the file on Windows.
        result = VaultDownload(path, size, "vault")
        result.headers = [("Content-Type", "application/octet-stream"), ("Content-Length", str(size)),
                          ("Content-Disposition", 'attachment; filename="Cogniva-vault.enc"')]
        return result
    except Exception:
        temp.cleanup()
        raise


def handle(db, state, sid, action, data, env):
    if action == "summary":
        import migration_local
        return migration_local.summary(db)
    ensure(LOCK.acquire(False), "api.migration_busy")
    try:
        if action in ("begin", "export"):
            folder = state / "imports"
            ensure(folder.resolve() == folder, "api.object_denied")
            folder.mkdir(mode=0o700, exist_ok=True)
            if action == "export":
                return export_safe(db, folder, data["passphrase"])
            begin(folder, sid, data)
        item = uploads.get(sid)
        if action == "status" and not item:
            return {}
        if action not in ("begin", "status"):
            uid = env.get("HTTP_X_UPLOAD_ID") if action == "chunk" else data.get("id")
            ensure(item and uid == item["id"], "api.migration_stale")
        item["seen"] = time.monotonic()
        if action == "cancel":
            discard(sid)
            return {}
        if action == "chunk":
            append(sid, item, env)
        elif action in ("preview", "apply"):
            scopes = data.get("scopes", "")
            if action == "apply":
                ensure(data.get("proof") and item.get("preview") == (data["proof"], scopes),
                       "api.migration_stale")
                del item["preview"]
                dirty = False
                def writing():
                    nonlocal dirty
                    dirty = True
                try:
                    # Keep the backup worker out until the local commit too.
                    guard = archive.transfer(restore="history" in scopes.split(",")) if item["kind"]=="content" else nullcontext()
                    with guard:
                        result = run(db, item, data, True, writing)
                        db.commit()
                except Exception as exc:
                    db.rollback()
                    if dirty:
                        item["partial"] = True
                        if scopes:item["partialScopes"] = scopes.split(",")
                        raise Issue("api.migration_partial") from exc
                    raise
                discard(sid)
                return result
            item.pop("preview", None)
            result = run(db, item, data, False)
            proof = secrets.token_hex(16)
            item["preview"] = (proof, scopes)
            return dict(result, proof=proof)
        else:
            ensure(action in ("begin", "status"), "api.invalid")
        info = dict(id=item["id"], kind=item["kind"], size=item["size"], offset=item["path"].stat().st_size)
        if item.get("partial"):
            info["partial"] = True
            if "partialScopes" in item:info["partialScopes"] = item["partialScopes"]
        if "meta" in item:
            info["scopes"] = item["meta"]["scopes"]
        return info
    except (zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError, UnicodeError, NotImplementedError) as exc:
        raise Issue("api.backup_corrupt") from exc
    finally:
        LOCK.release()
