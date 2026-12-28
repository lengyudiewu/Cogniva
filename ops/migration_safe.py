"""Password-protected transfer of current, owner-visible cabinet records only."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sys
from uuid import UUID, uuid4, uuid5

import cabinet
from studio import ensure, Issue

# Native extensions must be unpacked by prepare_safe.py before the read-only mount.
sys.path.insert(0, str(Path(__file__).with_name("_safe")))
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id


FORMAT = "cogniva-cabinet-1"
FIELDS = ("kind", "name", "purpose", "expires", "values")
KINDS = {"api", "pair", "ssh", "database", "certificate", "webhook", "note", "custom"}
LIMIT = 64 * 1024**2
CORRUPT = "api.backup_corrupt"


def _cipher(password, salt):
    ensure(isinstance(password, str) and 8 <= len(password) <= 256 and password == password.strip(),
           "api.password_length")
    kdf = Argon2id(salt=salt, length=32, iterations=3, lanes=4, memory_cost=65536)
    return Fernet(urlsafe_b64encode(kdf.derive(password.encode())))


def _labels(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cabinet_labels'").fetchone():
        return ()
    return db.execute("SELECT id,kind,name,version,removed FROM cabinet_labels ORDER BY id")


def _read(store, key, kind, name, version):
    record = store.read(key)
    ensure((record["kind"], record["name"], record["version"]) == (kind, name, version),
           "api.backup_changed")
    record.setdefault("purpose", "")
    return {k: record[k] for k in FIELDS}


def _allowed(item):
    return item["kind"] in KINDS and item["values"].get("auth") not in ("cookie", "oauth")


def _report(added=0):
    return dict(added=added, skipped=0, conflicts=0, items=[], warnings=[])


def _reconcile(db):
    if (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cabinet_pending'").fetchone()
            and db.execute("SELECT 1 FROM cabinet_pending LIMIT 1").fetchone()):
        cabinet.reconcile(db, cabinet.Store())
        ensure(not db.execute("SELECT 1 FROM cabinet_pending LIMIT 1").fetchone(), "api.backup_changed")


def export(db, path, password):
    with getattr(cabinet, "MUTATIONS", nullcontext()):
        _reconcile(db)
        return _export(db, path, password)


def _export(db, path, password):
    salt = secrets.token_bytes(16)
    cipher = _cipher(password, salt)
    items = []
    store = None
    for key, kind, name, version, removed in _labels(db):
        if removed or kind not in KINDS:
            continue
        store = store or cabinet.Store()
        item = _read(store, key, kind, name, version)
        if _allowed(item):
            cabinet.check(kind, item["values"])
            items.append(item)
    ensure(items, "api.migration_safe_empty")
    data = json.dumps(dict(format=FORMAT, items=items), ensure_ascii=False, separators=(",", ":")).encode()
    # A fresh 16-byte KDF salt followed by a binary Fernet token (including its MAC).
    sealed = salt + urlsafe_b64decode(cipher.encrypt(data))
    ensure(len(sealed) <= LIMIT, "api.migration_safe_size")
    with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as out:
        out.write(sealed)
    return _report(len(items))


class _Draft:
    """Run cabinet.save's full create validation without touching KV during preview."""
    @staticmethod
    def put(key, body, expected):
        return body


def _load(path, password):
    with path.open("rb") as src:
        sealed = src.read(LIMIT + 1)
    ensure(len(sealed) <= LIMIT, "api.migration_safe_size")
    ensure(16 < len(sealed), CORRUPT)
    try:
        cipher = _cipher(password, sealed[:16])
        data = json.loads(cipher.decrypt(urlsafe_b64encode(sealed[16:])))
        ensure(isinstance(data, dict) and data.get("format") == FORMAT and isinstance(data["items"], list), CORRUPT)
        drafts = []
        for item in data["items"]:
            ensure(isinstance(item, dict) and item.keys() == set(FIELDS) and
                   all(isinstance(item[k], str) for k in FIELDS if k != "values") and
                   isinstance(item["values"], dict) and _allowed(item), CORRUPT)
            form = dict(item, values=json.dumps(item["values"]))
            drafts.append(cabinet.save(_Draft(), None, form, None))
        return sha256(sealed).hexdigest(), drafts
    except (Issue, InvalidToken, ValueError, TypeError, KeyError, RecursionError):
        raise Issue(CORRUPT) from None


def _target(db):
    # Persist one random namespace before the first remote write. No source ID,
    # credential digest or import ledger is needed to locate an unacknowledged put.
    cabinet.index(db)
    db.execute("""CREATE TABLE IF NOT EXISTS cabinet_import_target(
        id INTEGER PRIMARY KEY CHECK(id=1), namespace TEXT NOT NULL)""")
    db.execute("INSERT OR IGNORE INTO cabinet_import_target VALUES(1,?)", (uuid4().hex,))
    db.commit()
    return UUID(db.execute("SELECT namespace FROM cabinet_import_target WHERE id=1").fetchone()[0])


def _create(db, store, key, draft):
    try:
        record = store.put(key, draft, 0)
    except Issue as exc:
        if exc.args != ("api.object_conflict",):
            raise
        # A timed-out CAS may already have succeeded. Recover only the exact
        # original creation, never an edited, granted or unrelated record.
        record = store.read(key)
        if record != dict(draft, version=1):
            return False
    cabinet.sync(db, key, record)
    db.commit()
    return True


def run(db, path, password, *, apply=False, writing=lambda: None):
    package, drafts = _load(path, password)
    with getattr(cabinet, "MUTATIONS", nullcontext()):
        if apply:
            _reconcile(db)
        return _merge(db, package, drafts, apply, writing)


def _merge(db, package, drafts, apply, writing):
    report = _report()
    if not drafts:
        return report
    target = None
    # Check only matching labels. A trashed label reserves its name without reading old versions.
    wanted = {(d["kind"], d["name"].casefold()) for d in drafts}
    current = {}
    store = None
    for key, kind, name, version, removed in _labels(db):
        label = kind, name.casefold()
        if label in wanted:
            matches = current.setdefault(label, [])
            if not removed:
                store = store or cabinet.Store()
                matches.append(_read(store, key, kind, name, version))

    for position, draft in enumerate(drafts):
        label = draft["kind"], draft["name"].casefold()
        item = {k: draft[k] for k in FIELDS}
        if item in current.get(label, ()):
            report["skipped"] += 1
            continue
        conflict = label in current
        if apply and not conflict:
            store = store or cabinet.Store()
            target = target or _target(db)
            key = uuid5(target, f"{package}:{position}").hex
            writing()
            conflict = not _create(db, store, key, draft)
        if conflict:
            report["conflicts"] += 1
            if len(report["items"]) < 20:
                report["items"].append(draft["name"][:48])
            continue
        current[label] = [item]
        report["added"] += 1
    return report
