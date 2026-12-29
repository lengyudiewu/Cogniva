"""Transfer platform resources in the workspace backup."""
import hashlib
import json
import re
from zipfile import BadZipFile
from zlib import error as DeflateError

import migration_local as migration
import resources
import studio

INDEX = "workspace/resources.json"
FILES = "workspace/resources/files/"
MAX_INDEX = 16 * 1024 * 1024
SLOTS = ("personal", "workbench")
valid = migration.valid
MISSING = migration.MISSING


def avatar(cfg, slot):
    return cfg.get("workAvatar") if slot == "workbench" else cfg.get("profile", {}).get("avatar")


def avatar_digest(value):
    if isinstance(value, str) and value.startswith("data:image/"):
        studio.validate_avatar(value)
        return hashlib.sha256(value.encode("utf8")).hexdigest()
    return None


def snapshot(db):
    manifest = dict(version=1, files=[], groups=[], tags=[], rules=[], references={})
    if migration.exists(db, "resource_files"):
        for key, table in (("groups","resource_groups"),("tags","resource_tags"),("rules","resource_rules")):
            manifest[key] = resources.records(db, f"SELECT * FROM {table} ORDER BY id")
        tags = {}
        for id, tag in db.execute("SELECT file,tag FROM resource_file_tags ORDER BY tag"):
            tags.setdefault(id, []).append(tag)
        for row in resources.records(db, "SELECT * FROM resource_files ORDER BY id"):
            row["kind"] = resources.category(row["name"])
            row["tags"] = tags.get(row["id"], [])
            manifest["files"].append(row)
        cfg = studio.config(db)
        for slot, id in resources.references(db).items():
            if slot in SLOTS and (proof := avatar_digest(avatar(cfg, slot))):
                manifest["references"][slot] = dict(file=id, avatar=proof)
    return manifest


def export(manifest, bundle):
    for row in manifest["files"]:
        digest = row["digest"]
        try:
            file = resources.object_path(row.pop("location"), digest)
            with file.open("rb") as stream:
                raw = stream.read(resources.MAX_FILE+1)
        except OSError:
            raise studio.Issue("api.resource_storage") from None
        studio.ensure(len(raw) == row["size"] and hashlib.sha256(raw).hexdigest() == digest,
                      "api.resource_storage")
        bundle.writestr(FILES + digest, raw)
    data = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode()
    studio.ensure(len(data) <= MAX_INDEX, "api.length")
    bundle.writestr(INDEX, data)
    return len(manifest["files"])


def integer(value, minimum=1):
    return type(value) is int and minimum <= value <= 2**63-1


def checked_name(name, limit):
    try:
        return resources.unique_name(name, limit) == name
    except studio.Issue:
        return False


def index_rows(rows):
    valid(isinstance(rows, list))
    result = {}
    for row in rows:
        id = row["id"]
        valid(integer(id) and id not in result)
        result[id] = row
    return result


def digest_ok(digest):
    return isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest)


def read_manifest(bundle):
    info = bundle.getinfo(INDEX)
    valid(info.file_size <= MAX_INDEX and not info.is_dir())
    try:
        data = json.loads(bundle.read(info))
    except (BadZipFile, RuntimeError, EOFError, DeflateError):
        raise studio.Issue(migration.CORRUPT) from None
    valid(data["version"] == 1)
    groups, tags, rules, files = (index_rows(data[k]) for k in ("groups","tags","rules","files"))
    refs = data["references"]
    children, folder_names = {0: []}, set()
    for id, row in groups.items():
        parent, name = row["parent"], row["name"]
        valid(integer(parent, 0) and (parent == 0 or parent in groups))
        valid(checked_name(name, 120) and (parent, name) not in folder_names)
        children.setdefault(parent, []).append(id)
        folder_names.add((parent, name))
    order = list(children[0])
    for id in order:
        order.extend(children.get(id, ()))
    valid(len(order) == len(groups))
    names = set()
    for row in tags.values():
        name = row["name"]
        valid(checked_name(name, 60) and name not in names)
        names.add(name)
    for row in rules.values():
        field, value, target = row["field"], row["value"], row["target"]
        valid(integer(target, 0) and (target == 0 or target in groups))
        valid(checked_name(value, 120) and resources.valid_rule(field, value))
    digests = set()
    for row in files.values():
        valid(integer(row["size"]) and row["size"] <= resources.MAX_FILE and integer(row["created"], 0))
        valid(row["removed"] is None or integer(row["removed"], 0))
        valid(type(row["favorite"]) is int and row["favorite"] in (0, 1))
        group = row["folder"]
        valid(integer(group, 0) and (group == 0 or group in groups))
        raw_tags = row["tags"]
        valid(isinstance(raw_tags, list) and all(integer(t) and t in tags for t in raw_tags)
              and len(set(raw_tags)) == len(raw_tags))
        try:
            valid(resources.file_name(row["name"]) == row["name"])
        except studio.Issue:
            raise studio.Issue(migration.CORRUPT) from None
        digest = row["digest"]
        valid(digest_ok(digest) and digest not in digests)
        valid(row["kind"] == resources.category(row["name"]) and row["source"] in resources.SOURCES)
        digests.add(digest)
    for slot, ref in refs.items():
        file = ref["file"]
        valid(slot in SLOTS and integer(file) and file in files and files[file]["kind"] == "image"
              and files[file]["removed"] is None and digest_ok(ref["avatar"]))
    names = [name for name in bundle.namelist() if name.startswith(FILES) or name == INDEX]
    valid(len(names) == len(files) + 1 and set(names) == {INDEX, *(FILES + d for d in digests)})
    return order, groups, tags, rules, files, refs


def data_for(bundle, row):
    try:
        info = bundle.getinfo(FILES + row["digest"])
        valid(info.file_size == row["size"])
        raw = bundle.read(info)
    except (KeyError, BadZipFile, RuntimeError, EOFError, DeflateError):
        raise studio.Issue(migration.CORRUPT) from None
    valid(len(raw) == row["size"] and hashlib.sha256(raw).hexdigest() == row["digest"]
          and not re.search(rb"-----BEGIN [A-Z ]*(?:PRIVATE KEY|CERTIFICATE)-----", raw))
    return raw


def merge_groups(db, out, order, groups, installed):
    old = {(row["parent"], row["name"]): row["id"]
           for row in db.execute("SELECT * FROM resource_groups")} if installed else {}
    mapped = {0: 0}
    for id in order:
        row = groups[id]
        key = mapped[row["parent"]], row["name"]
        existing = old.get(key, MISSING)
        if out.accept("group/" + row["name"], existing, existing):
            mapped[id] = db.execute("INSERT INTO resource_groups(parent,name) VALUES(?,?)", key).lastrowid
        else:
            mapped[id] = -id if existing is MISSING else existing
    return mapped


def merge_tags(db, out, tags, installed):
    old = dict(db.execute("SELECT name,id FROM resource_tags")) if installed else {}
    mapped = {}
    for id, row in tags.items():
        name = row["name"]
        existing = old.get(name, MISSING)
        if out.accept("tag/" + name, existing, existing):
            mapped[id] = db.execute("INSERT INTO resource_tags(name) VALUES(?)", (name,)).lastrowid
        else:
            mapped[id] = -id if existing is MISSING else existing
    return mapped


def merge_rules(db, out, rules, groups, installed):
    local = {}
    if installed:
        for field, value, target in db.execute("SELECT field,value,target FROM resource_rules ORDER BY id"):
            local.setdefault((field, value), []).append(target)
    count = {}
    for id in sorted(rules):
        row = rules[id]
        key = row["field"], row["value"]
        target = groups[row["target"]]
        options = local.get(key)
        full = (*key, target)
        count[full] = count.get(full, 0) + 1
        copies = options.count(target) if options else 0
        old = target if copies >= count[full] else MISSING if copies or not options else options[0]
        if out.accept("rule/" + row["value"], old, target):
            db.execute("INSERT INTO resource_rules(field,value,target) VALUES(?,?,?)", full)


def merge_files(db, bundle, out, files, groups, tags, installed, added):
    old = {r["digest"]: r for r in db.execute("SELECT * FROM resource_files")} if installed else {}
    local_tags = {}
    if installed:
        for id, tag in db.execute("SELECT file,tag FROM resource_file_tags ORDER BY tag"):
            local_tags.setdefault(id, []).append(tag)
    fields = ("name", "size", "kind", "folder", "source", "favorite", "removed")
    mapped = {}
    for id, row in files.items():
        digest = row["digest"]
        existing = old.get(digest)
        data = dict(row, folder=groups[row["folder"]])
        tag_ids = sorted(tags[tag] for tag in row["tags"])
        proposed = [data[field] for field in fields] + [tag_ids]
        prior = MISSING if existing is None else ([existing[field] for field in fields] +
                                                   [local_tags.get(existing["id"], [])])
        insert = out.accept(row["name"], prior, proposed)
        if out.apply:
            location = resources.current_location(db) if insert else existing["location"]
            try:
                path = resources.object_path(location, digest)
                if existing is None and not path.exists():
                    added.append(path)
                # An existing row may outlive a lost disk. Restore missing bytes
                # by digest without replacing the destination's metadata.
                resources.place(path, digest, lambda stream: stream.write(data_for(bundle, row)))
            except OSError:
                raise studio.Issue("api.resource_storage") from None
        if insert:
            result = db.execute("""INSERT INTO resource_files(digest,name,size,kind,folder,location,
                                   source,favorite,created,removed) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                                (digest, data["name"], data["size"], data["kind"], data["folder"],
                                 location, data["source"], data["favorite"], data["created"], data["removed"]))
            mapped[id] = result.lastrowid
            db.executemany("INSERT INTO resource_file_tags VALUES(?,?)",
                           ((result.lastrowid, tag) for tag in tag_ids))
        elif existing is None:
            mapped[id] = -id
        elif existing["removed"] is None and existing["kind"] == "image":
            mapped[id] = existing["id"]
    return mapped


def merge_references(db, out, refs, mapped, bundle, installed):
    cfg = studio.config(db)
    local = resources.references(db) if installed else {}
    prefs = json.loads(bundle.read("workspace/preferences.json")) if not out.apply else {}
    for slot, ref in refs.items():
        current = avatar(cfg, slot)
        # Settings preview leaves the actual configuration unchanged.
        if not current and not out.apply:
            current = avatar(prefs, slot)
        if ref["file"] not in mapped:
            continue
        if avatar_digest(current) != ref["avatar"]:
            if current:
                out.accept("avatar/" + slot, avatar_digest(current), ref["avatar"])
            continue
        id = mapped[ref["file"]]
        if out.accept("avatar/" + slot, local.get(slot, MISSING), id):
            resources.bind(db, slot, id)


def restore(db, bundle, out, *, settings=False):
    with migration.validated(), resources.discard_copies_on_error() as added:
        order, groups, tags, rules, files, refs = read_manifest(bundle)
        # Finish integrity checks before changing metadata or writing files.
        for row in files.values():
            data_for(bundle, row)
        installed = migration.exists(db, "resource_files")
        if out.apply:
            if not installed:
                resources.init(db)
            resources.lock(db)
        group_ids = merge_groups(db, out, order, groups, installed)
        tag_ids = merge_tags(db, out, tags, installed)
        merge_rules(db, out, rules, group_ids, installed)
        before = out["added"]
        file_ids = merge_files(db, bundle, out, files, group_ids, tag_ids, installed, added)
        out["resourceFiles"] = out["added"] - before
        if settings and refs:
            merge_references(db, out, refs, file_ids, bundle, installed)
