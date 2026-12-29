"""Persistent files uploaded through the platform."""
from contextlib import contextmanager
import hashlib
import threading
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time

from studio import ensure, Issue

ROOTS = {"local": Path("/state/resources"), "extra": Path("/resources/files")}
MAX_FILE = 32 * 1024 * 1024
TYPES = {
    "image": set("png jpeg jpg gif webp avif bmp ico heic tif tiff svg".split()),
    "document": set("pdf doc docx xls xlsx ppt pptx md txt csv rtf odt ods odp".split()),
    "media": set("mp4 webm mov mkv mp3 wav m4a ogg flac aac".split()),
}
SOURCES = {"upload", "avatar"}
AVATAR_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
PRIVATE = set("pem key crt cer der p12 pfx jks ppk kdbx env keystore".split())
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS resource_settings (
        id INTEGER PRIMARY KEY CHECK(id=1), location TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS resource_groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT, parent INTEGER NOT NULL, name TEXT NOT NULL,
        UNIQUE(parent,name))""",
    """CREATE TABLE IF NOT EXISTS resource_tags (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE)""",
    """CREATE TABLE IF NOT EXISTS resource_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT, field TEXT NOT NULL, value TEXT NOT NULL,
        target INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS resource_files (
        id INTEGER PRIMARY KEY AUTOINCREMENT, digest TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL, size INTEGER NOT NULL, kind TEXT NOT NULL, folder INTEGER NOT NULL,
        location TEXT NOT NULL, source TEXT NOT NULL, favorite INTEGER NOT NULL DEFAULT 0,
        created INTEGER NOT NULL, removed INTEGER)""",
    """CREATE TABLE IF NOT EXISTS resource_file_tags (
        file INTEGER NOT NULL, tag INTEGER NOT NULL, PRIMARY KEY(file,tag))""",
    """CREATE TABLE IF NOT EXISTS resource_references (
        slot TEXT PRIMARY KEY, file INTEGER NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS resource_references_file ON resource_references(file)""",
    """CREATE TABLE IF NOT EXISTS resource_cleanup (
        location TEXT NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(location,digest))""",
)

def init(db):
    for ddl in SCHEMA:
        db.execute(ddl)
    if not db.execute("SELECT 1 FROM resource_settings WHERE id=1").fetchone():
        db.execute("INSERT OR IGNORE INTO resource_settings VALUES(1,'local')")


def lock(db):
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    else:
        db.execute("UPDATE resource_settings SET location=location WHERE id=1")


def records(db, query, values=()):
    return [dict(row) for row in db.execute(query, values)]


def require(db, table, id):
    # Table names are internal and never supplied by the caller.
    ensure(type(id) is int and id > 0, "api.invalid")
    row = db.execute(f"SELECT * FROM {table} WHERE id=?", (id,)).fetchone()
    ensure(row is not None, "api.resource_missing")
    return row


def unique_name(value, limit=120):
    ensure(isinstance(value, str), "api.invalid")
    value = value.strip()
    ensure(0 < len(value) <= limit and value.isprintable() and value not in (".", "..")
           and not any(c in value for c in ('/', '\\', ':')), "api.invalid")
    return value


def extension(name):
    return Path(name).suffix.lstrip(".").lower()


def category(name):
    ext = extension(name)
    return next((kind for kind, exts in TYPES.items() if ext in exts), "other")


def file_name(value):
    name = unique_name(value, 200)
    ensure(extension(name) not in PRIVATE and name.lower() != ".env"
           and not re.fullmatch(r"id_(rsa|ecdsa|ed25519|dsa)", name, re.I), "api.resource_private")
    return name


def ids(values):
    ensure(isinstance(values, list) and len(values) <= 250 and
           all(type(v) is int and v > 0 for v in values), "api.invalid")
    return list(dict.fromkeys(values))


def marks(values):
    return ",".join("?" for _ in values)


def current_location(db):
    return db.execute("SELECT location FROM resource_settings WHERE id=1").fetchone()[0]


def root_for(location):
    ensure(isinstance(location, str) and location in ROOTS, "api.invalid")
    root = ROOTS[location]
    if location == "local":
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    ensure(root.is_dir() and not root.is_symlink() and root.resolve() == root.absolute(),
           "api.resource_storage")
    return root


def object_path(location, digest):
    ensure(bool(re.fullmatch("[a-f0-9]{64}", digest)), "api.invalid")
    path = root_for(location) / digest[:2] / digest
    ensure(path.resolve() == path.absolute(), "api.resource_storage")
    return path


def digest_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def place(target, digest, write):
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if target.is_file() and digest_file(target) == digest:
        return
    stage = target.with_suffix(".part")
    try:
        stage.unlink(missing_ok=True)
        with stage.open("xb") as stream:
            write(stream)
            stream.flush()
            os.fsync(stream.fileno())
        ensure(digest_file(stage) == digest, "api.resource_storage")
        stage.replace(target)
    finally:
        stage.unlink(missing_ok=True)


@contextmanager
def discard_copies_on_error():
    added = []
    try:
        yield added
    except Exception:
        for path in added:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def queue_cleanup(db, location, digest):
    db.execute("INSERT OR IGNORE INTO resource_cleanup VALUES(?,?)", (location, digest))


def cleanup(db):
    """Finish previously confirmed deletes or storage moves, retrying unavailable volumes."""
    for location, digest in db.execute("SELECT location,digest FROM resource_cleanup").fetchall():
        if not db.execute("SELECT 1 FROM resource_files WHERE location=? AND digest=?",
                          (location, digest)).fetchone():
            try:
                object_path(location, digest).unlink(missing_ok=True)
            except (OSError, Issue):
                continue
        db.execute("DELETE FROM resource_cleanup WHERE location=? AND digest=?", (location, digest))


def first_group(rules, name, kind, source, fallback=0):
    for rule in rules:
        value = rule["value"]
        field = rule["field"]
        if (field == "type" and value == kind or field == "source" and value == source
                or field == "name" and value.casefold() in name.casefold()):
            return rule["target"]
    return fallback


def upload(db, name, content, source="upload", group=None):
    name = file_name(name)
    ensure(isinstance(content, bytes) and 0 < len(content) <= MAX_FILE, "api.length")
    ensure(isinstance(source, str) and source in SOURCES, "api.invalid")
    ensure(not re.search(rb"-----BEGIN [A-Z ]*(?:PRIVATE KEY|CERTIFICATE)-----", content),
           "api.resource_private")
    digest = hashlib.sha256(content).hexdigest()
    lock(db)
    old = db.execute("SELECT id,location,removed,name,kind,folder FROM resource_files WHERE digest=?", (digest,)).fetchone()
    if old and source=="avatar":
        ensure(extension(old["name"]) in AVATAR_EXTENSIONS, "api.avatar_conflict")
    if not old and group is not None:
        group = target_group(db, group)
    location = old["location"] if old else current_location(db)
    try:
        place(object_path(location, digest), digest, lambda stream: stream.write(content))
    except OSError:
        raise Issue("api.resource_storage") from None
    if old:
        if old["removed"]:
            db.execute("UPDATE resource_files SET removed=NULL WHERE id=?", (old["id"],))
        return {"id": old["id"], "reused": True, "name": old["name"],
                "type": old["kind"], "group": old["folder"]}
    kind = category(name)
    if group is None:
        group = first_group(db.execute("SELECT * FROM resource_rules ORDER BY id"), name, kind, source)
    result = db.execute("""INSERT INTO resource_files(digest,name,size,kind,folder,location,source,created)
                           VALUES(?,?,?,?,?,?,?,?)""",
                        (digest, name, len(content), kind, group, location, source, int(time.time())))
    return {"id": result.lastrowid, "reused": False, "name": name, "type": kind, "group": group}


def content(db, id):
    row = require(db, "resource_files", id)
    ensure(row["removed"] is None, "api.resource_missing")
    try:
        path = object_path(row["location"], row["digest"])
        with path.open("rb") as stream:
            data = stream.read(row["size"] + 1)
        ensure(len(data) == row["size"], "api.resource_storage")
    except OSError:
        # A move may have completed since this read began.
        fresh = require(db, "resource_files", id)
        if fresh["location"] != row["location"]:
            return content(db, id)
        raise Issue("api.resource_storage") from None
    return row["name"], data


def references(db):
    return dict(db.execute("SELECT slot,file FROM resource_references"))


def bind(db, slot, id):
    ensure(isinstance(slot, str) and (slot in {"personal", "workbench"} or
           re.fullmatch(r"member:[a-zA-Z0-9_-]{1,120}", slot)), "api.invalid")
    lock(db)
    if id is None:
        db.execute("DELETE FROM resource_references WHERE slot=?", (slot,))
    else:
        row = require(db, "resource_files", id)
        ensure(row["removed"] is None and row["kind"] == "image", "api.invalid")
        db.execute("""INSERT INTO resource_references VALUES(?,?)
                      ON CONFLICT(slot) DO UPDATE SET file=excluded.file""", (slot, id))


def listing(db):
    tag_by_file, refs_by_file = {}, {}
    for file, tag in db.execute("SELECT file,tag FROM resource_file_tags ORDER BY tag"):
        tag_by_file.setdefault(file, []).append(tag)
    for slot, file in references(db).items():
        refs_by_file.setdefault(file, []).append(slot)
    items = records(db, """SELECT id,name,size AS bytes,kind AS type,folder AS "group",created,
                           favorite AS fav,removed IS NOT NULL AS gone,source FROM resource_files
                           ORDER BY created DESC,id DESC""")
    for item in items:
        item.update(tags=tag_by_file.get(item["id"], []), refs=sorted(refs_by_file.get(item["id"], [])),
                    fav=bool(item["fav"]), gone=bool(item["gone"]))
    groups = [{"id": 0, "name": "", "parent": 0}] + records(
        db, "SELECT id,name,parent FROM resource_groups ORDER BY name,id")
    locations = []
    for id in ROOTS:
        try:
            available = root_for(id)
            free = shutil.disk_usage(available).free if os.access(available, os.W_OK) else None
        except (OSError, Issue):
            free = None
        locations.append({"id": id, "free": free})
    return {"items": items, "groups": groups, "tags": records(db, "SELECT * FROM resource_tags ORDER BY name"),
            "rules": records(db, 'SELECT id,field,value,target AS "group" FROM resource_rules ORDER BY id'),
            "locations": locations, "location": current_location(db)}


def target_group(db, value):
    if type(value) is int and value == 0:
        return 0
    return require(db, "resource_groups", value)["id"]


def tree(db, action, d):
    id = d.get("id")
    if action == "delete-group":
        row = require(db, "resource_groups", id)
        db.execute("UPDATE resource_files SET folder=0 WHERE folder=?", (id,))
        db.execute("DELETE FROM resource_rules WHERE target=?", (id,))
        db.execute("DELETE FROM resource_groups WHERE id=?", (id,))
        # The destination may already contain a same-named group.
        for child in db.execute("SELECT id,name FROM resource_groups WHERE parent=? ORDER BY id",
                                (id,)).fetchall():
            name, pos = child["name"], 2
            while db.execute("SELECT 1 FROM resource_groups WHERE parent=? AND name=?",
                             (row["parent"], name)).fetchone():
                suffix = f" ({pos})"
                name = child["name"][:120-len(suffix)] + suffix
                pos += 1
            db.execute("UPDATE resource_groups SET parent=?,name=? WHERE id=?",
                       (row["parent"], name, child["id"]))
        return {}
    parent = target_group(db, d.get("parent", 0))
    name = unique_name(d.get("name"))
    if id is None:
        result = db.execute("INSERT INTO resource_groups(parent,name) VALUES(?,?)", (parent, name))
        return {"id": result.lastrowid}
    require(db, "resource_groups", id)
    ensure(not db.execute("""WITH RECURSIVE descendants(id) AS
        (SELECT ? UNION SELECT g.id FROM resource_groups g JOIN descendants d ON g.parent=d.id)
        SELECT 1 FROM descendants WHERE id=?""", (id, parent)).fetchone(), "api.resource_group_cycle")
    db.execute("UPDATE resource_groups SET parent=?,name=? WHERE id=?", (parent, name, id))
    return {"id": id}


def tag(db, action, d):
    id = d.get("id")
    if action == "delete-tag":
        require(db, "resource_tags", id)
        db.execute("DELETE FROM resource_file_tags WHERE tag=?", (id,))
        db.execute("DELETE FROM resource_tags WHERE id=?", (id,))
        return {}
    name = unique_name(d.get("name"), 60)
    if id is None:
        return {"id": db.execute("INSERT INTO resource_tags(name) VALUES(?)", (name,)).lastrowid}
    require(db, "resource_tags", id)
    db.execute("UPDATE resource_tags SET name=? WHERE id=?", (name, id))
    return {"id": id}


def valid_rule(field, value):
    return (field == "name" or field == "source" and value in SOURCES
            or field == "type" and value in TYPES.keys() | {"other"})


def rule(db, action, d):
    id = d.get("id")
    if action == "delete-rule":
        require(db, "resource_rules", id)
        db.execute("DELETE FROM resource_rules WHERE id=?", (id,))
        return {}
    field, value = d.get("field"), unique_name(d.get("value"))
    ensure(valid_rule(field, value), "api.invalid")
    group = target_group(db, d.get("group"))
    if id is None:
        return {"id": db.execute("INSERT INTO resource_rules(field,value,target) VALUES(?,?,?)",
                                 (field, value, group)).lastrowid}
    require(db, "resource_rules", id)
    db.execute("UPDATE resource_rules SET field=?,value=?,target=? WHERE id=?",
               (field, value, group, id))
    return {"id": id}


def edit_files(db, action, d):
    if action == "rename":
        row = require(db, "resource_files", d.get("id"))
        ensure(row["removed"] is None, "api.invalid")
        suffix = Path(row["name"]).suffix
        name = unique_name(d.get("name"), 200)
        if suffix and not name.casefold().endswith(suffix.casefold()):
            name += suffix
        db.execute("UPDATE resource_files SET name=?,kind=? WHERE id=?", (file_name(name), category(name), row["id"]))
        return
    files = [require(db, "resource_files", id) for id in ids(d.get("ids"))]
    if not files:
        return
    trashed = action in {"restore", "purge"}
    ensure(all((f["removed"] is not None) == trashed for f in files), "api.resource_missing")
    file_ids = [f["id"] for f in files]
    where = f"WHERE id IN ({marks(file_ids)})"
    if action in {"trash", "purge"}:
        ensure(not db.execute(f"SELECT 1 FROM resource_references WHERE file IN ({marks(file_ids)})",
                              file_ids).fetchone(), "api.resource_in_use")
    if action == "move":
        db.execute(f"UPDATE resource_files SET folder=? {where}",
                   (target_group(db, d.get("group")), *file_ids))
    elif action == "favorite":
        value = d.get("fav")
        ensure(type(value) is bool, "api.invalid")
        db.execute(f"UPDATE resource_files SET favorite=? {where}", (value, *file_ids))
    elif action == "tags":
        tags = [require(db, "resource_tags", id)["id"] for id in ids(d.get("tags"))]
        # Leave indeterminate tags on their original files in the same transaction.
        keep = [tag for tag in ids(d.get("keep", [])) if tag not in tags]
        condition = f" AND tag NOT IN ({marks(keep)})" if keep else ""
        db.execute(f"DELETE FROM resource_file_tags WHERE file IN ({marks(file_ids)}){condition}", file_ids + keep)
        db.executemany("INSERT INTO resource_file_tags VALUES(?,?)",
                       ((id, tag) for id in file_ids for tag in tags))
    elif action == "classify":
        rules = db.execute("SELECT * FROM resource_rules ORDER BY id").fetchall()
        db.executemany("UPDATE resource_files SET folder=? WHERE id=?",
                       ((first_group(rules, f["name"], f["kind"], f["source"], fallback=f["folder"]),
                         f["id"]) for f in files))
    elif action == "trash":
        db.execute(f"UPDATE resource_files SET removed=? {where}", (int(time.time()), *file_ids))
    elif action == "restore":
        db.execute(f"UPDATE resource_files SET removed=NULL {where}", file_ids)
    elif action == "purge":
        for row in files:
            queue_cleanup(db, row["location"], row["digest"])
        db.execute(f"DELETE FROM resource_file_tags WHERE file IN ({marks(file_ids)})", file_ids)
        db.execute(f"DELETE FROM resource_files {where}", file_ids)


def migrate(db, location):
    root_for(location)
    files = db.execute("SELECT location,digest FROM resource_files WHERE location<>?",
                       (location,)).fetchall()
    try:
        with discard_copies_on_error() as added:
            for old, digest in files:
                target = object_path(location, digest)
                if target.exists() and digest_file(target) == digest:
                    continue
                source = object_path(old, digest)
                with source.open("rb") as stream:
                    place(target, digest, lambda out: shutil.copyfileobj(stream, out))
                added.append(target)
    except (OSError, Issue):
        raise Issue("api.resource_storage") from None

    for old, digest in files:
        queue_cleanup(db, old, digest)
    db.execute("UPDATE resource_files SET location=? WHERE location<>?", (location, location))
    db.execute("UPDATE resource_settings SET location=? WHERE id=1", (location,))


# Waitress runs one web process. Exclude physical deletion while a ZIP reads
# its immutable objects, without blocking uploads or unrelated SQLite writers.
_file_transfer = threading.Lock()


@contextmanager
def preserve_objects():
    ensure(_file_transfer.acquire(False), "api.resource_busy")
    try:
        yield
    finally:
        _file_transfer.release()


def handle(db, action, d):
    if action == "retention":
        import retention
        return retention.settings(db, "resources", d)
    if action in {"storage", "purge"}:
        with preserve_objects():
            return dispatch(db, action, d)
    return dispatch(db, action, d)


def dispatch(db, action, d):
    if action == "list":
        return listing(db)
    lock(db)
    try:
        if action in {"group", "delete-group"}:
            return tree(db, action, d)
        if action in {"tag", "delete-tag"}:
            return tag(db, action, d)
        if action in {"rule", "delete-rule"}:
            return rule(db, action, d)
        if action == "storage":
            migrate(db, d.get("location"))
        elif action in {"tags", "move", "favorite", "trash", "restore", "purge", "classify", "rename"}:
            edit_files(db, action, d)
        else:
            raise Issue("api.invalid")
    except sqlite3.IntegrityError:
        raise Issue("api.resource_duplicate") from None
    except OSError:
        raise Issue("api.resource_storage") from None
    if action in {"purge", "storage"}:
        # Metadata must commit before removing any of its previous files.
        db.commit()
        lock(db)
        cleanup(db)
    return {}
