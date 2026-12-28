"""Merge Cogniva's per-directory OVPack v3 exports using ordinary OV identities."""
from collections import defaultdict
import base64
import hashlib
import io
import json
import re
import secrets
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, ProxyHandler, build_opener
import zipfile

import archive
import knowledge
import viking
from studio import Issue, ensure

RECORDS = "_ovpack/index_records.jsonl"
DENSE = "_ovpack/dense.f32"
MANIFEST = "_ovpack/manifest.json"
RECOVERED = viking.LIBRARY + "/recovered-skills"
SIDECARS = {".abstract.md", ".overview.md"}
SCALARS = {"type", "context_type", "level", "name", "description", "tags", "abstract", "md5"}


def valid(condition):
    ensure(condition, "api.backup_corrupt")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(entries):
    return sha(encode([dict(path=p, size=e["size"], sha256=e["sha256"])
                       for p, e in sorted(entries.items()) if e["kind"] == "file"]))


def roots(role):
    home = "viking://user/" + role + "/"
    branches = {k: "memory" for k in ("skills", "memories", "peers")}
    branches["sessions"] = "history"
    if role in viking.AGENTS:
        branches["resources/notebook"] = "memory"
    else:
        branches["resources"] = "history"
    if role != "owner":
        branches["resources/reports"] = "compiled"
    result = {home + k: v for k, v in branches.items()}
    if role == "owner":
        result.update({viking.LIBRARY: "knowledge", viking.INBOX: "knowledge",
                       viking.COMPILED: "compiled", knowledge.SKILLS: "memory"})
    return result


def inventory(bundle, package, z):
    uri, name = package["uri"], package["file"]
    base = uri.rsplit("/", 1)[1] + "/"
    report = json.loads(z.read(base + MANIFEST))
    owner = package["role"] if uri.startswith("viking://user/") else None
    root = report["root"]
    valid(report["kind"] == "openviking.ovpack" and report["format_version"] == 3
          and root["uri"] == uri and root["scope"] == uri.split("/")[2] and root["name"] + "/" == base
          and root.get("user_id") == owner and "acl" not in report)
    entries, expected = {}, {base + MANIFEST, base + RECORDS}
    for entry in report["entries"]:
        p = entry["path"]
        valid(isinstance(p, str) and p not in entries and entry.get("user_id") == owner
              and entry["kind"] in ("directory", "file") and "live_context_mount" not in entry
              and "acl" not in entry and not re.search(r"[\\?#%\s\x00-\x1f\x7f]", p)
              and (not p or all(s not in ("", ".", "..", ".relations.json") for s in p.split("/"))))
        entries[p] = entry
        if entry["kind"] == "file":
            member = base + "files/" + p
            expected.add(member)
            valid(p and z.getinfo(member).file_size == entry["size"])
            with z.open(member) as stream:
                valid(hashlib.file_digest(stream, "sha256").hexdigest() == entry["sha256"])
    valid(entries[""]["kind"] == "directory" and all(
        entries[p.rpartition("/")[0]]["kind"] == "directory" for p in entries))
    valid(digest(entries) == report["content_sha256"] == package["sha256"])
    index = report["index"]
    dense = index.get("dense")
    if dense:
        expected.add(base + DENSE)
        valid(package["vectors"] and dense["path"] == DENSE and dense["dimensions"] > 0
              and dense["dtype"] == "float32" and dense["byte_order"] == "little"
              and z.getinfo(base + DENSE).file_size == dense["count"] * dense["dimensions"] * 4)
        with z.open(base + DENSE) as stream:
            valid(hashlib.file_digest(stream, "sha256").hexdigest() == dense["sha256"])
    valid(len(z.namelist()) == len(set(z.namelist()))
          and expected == {i.filename for i in z.infolist() if not i.is_dir()})
    raw = z.read(base + RECORDS)
    valid(index["records"]["path"] == RECORDS and sha(raw) == index["records"]["sha256"])
    records = defaultdict(list)
    offset = 0
    lines = raw.splitlines()
    valid(len(lines) == index["records"]["count"])
    ids = set()
    for line in lines:
        row = json.loads(line)
        p = row["path"]
        valid(row["record_id"] and row["record_id"] not in ids and row["kind"] == entries[p]["kind"]
              and row.get("user_id") == owner and type(row["level"]) is int
              and set(row.get("scalars", {})) <= SCALARS)
        ids.add(row["record_id"])
        if row.get("vector"):
            ref = row["vector"]["dense"]
            valid(dense and ref["offset"] == offset and ref["dimensions"] == dense["dimensions"])
            offset += ref["dimensions"]
        records[p].append(row)
    valid(not dense or offset == dense["count"] * dense["dimensions"])
    labels = {}
    if uri in knowledge.ROOTS or uri.endswith("/resources/notebook"):
        valid(package["tags"] == name + ".tags.jsonl")
        with bundle.open(package["tags"]) as stream:
            for line in stream:
                label = json.loads(line)
                p, tags = label["path"], label["tags"]
                valid(p not in labels and entries[p]["sha256"] == label["sha256"]
                      and isinstance(tags, list) and all(re.match(r"^(title|by|kind|origin|issue)=", t) for t in tags))
                labels[p] = tags
        valid(set(labels) == {p for p, e in entries.items() if e["kind"] == "file"
                              and p.endswith(".md") and viking.path_ok(uri + "/" + p, [uri])})
    else:
        valid("tags" not in package)
    return entries, records, dense, labels


def subtree(z, source, target, entries, records, dense, prefix, paths):
    # OV's skip policy skips an entire existing root. Rebase only a missing
    # branch, including its vector records, without replacing the parent.
    name = target.rsplit("/", 1)[1]
    root = dict(name=name, uri=target, scope=target.split("/")[2])
    if root["scope"] == "user":
        root["user_id"] = target.split("/")[3]
    output = io.BytesIO()
    subset, lines, vectors = {}, [], bytearray()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr(name + "/", b"")
        for p in paths:
            rel = p[len(prefix):].lstrip("/")
            entry = entries[p]
            subset[rel] = dict(entry, path=rel)
            member = name + "/files" + ("/" + rel if rel else "")
            if entry["kind"] == "directory":
                out.writestr(member + "/", b"")
            else:
                out.writestr(member, z.read(source + "/files/" + p))
            for row in records.get(p, []):
                item = dict(row, path=rel)
                if row.get("vector"):
                    ref = row["vector"]["dense"]
                    start, size = ref["offset"] * 4, ref["dimensions"] * 4
                    item["vector"] = dict(dense=dict(ref, offset=len(vectors)//4))
                    vectors.extend(dense[start:start + size])
                lines.append(encode(item) + b"\n")
        raw = b"".join(lines)
        index = dict(records=dict(path=RECORDS, count=len(lines), sha256=sha(raw)))
        out.writestr(name + "/" + RECORDS, raw)
        if vectors:
            info = json.loads(z.read(source + "/" + MANIFEST))["index"]["dense"]
            index["dense"] = dict(info, count=len(vectors)//4//info["dimensions"], sha256=sha(vectors))
            out.writestr(name + "/" + DENSE, vectors)
        report = dict(kind="openviking.ovpack", format_version=3, root=root, entries=list(subset.values()),
                      content_sha256=digest(subset), index=index)
        out.writestr(name + "/" + MANIFEST, encode(report))
    return output.getvalue(), report


def history_pack(native, uri, report, vectors):
    # The root summary and its embedding may describe excluded reports.
    pkg = dict(uri=uri, role=uri.split("/")[3], file="", vectors=vectors, sha256=report["content_sha256"])
    entries, records, dense, _ = inventory(None, pkg, native)
    paths = [p for p in entries if p.split("/")[0] != "reports" and p not in SIDECARS]
    if not any(entries[p]["kind"] == "file" for p in paths):
        return None, None
    records.pop("", None)
    data = native.read("resources/" + DENSE) if dense else None
    return subtree(native, "resources", uri, entries, records, data, "", paths)


def request(c, route, data=None, headers=None):
    req = Request(viking.SERVICE + "/api/v1/" + route, data, {
        "X-API-Key": c.key, "X-OpenViking-Agent": c.user, **(headers or {})})
    return build_opener(ProxyHandler({}), viking.Direct()).open(req, timeout=240)


def upload(c, uri, data):
    boundary = secrets.token_hex(18)
    head = ('--' + boundary + '\r\nContent-Disposition: form-data; name="file"; filename="data.ovpack"'
            '\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
    body = head + data + ("\r\n--" + boundary + "--\r\n").encode()
    with request(c, "resources/temp_upload", body,
                 {"Content-Type": "multipart/form-data; boundary=" + boundary}) as res:
        ticket = json.load(res)["result"]["temp_file_id"]
    result = c("pack/import", dict(parent=uri.rsplit("/", 1)[0], temp_file_id=ticket,
               on_conflict="fail", vector_mode="auto", wait=True), timeout=240)
    ensure(result["uri"] == uri, "api.operation_failed")


def stat(c, uri):
    try:
        return c("fs/stat", uri=uri)
    except HTTPError as exc:
        if exc.code != 404:
            raise
        return None


def fingerprint(c, uri):
    with request(c, "content/download?" + urlencode(dict(uri=uri))) as res:
        return hashlib.file_digest(res, "sha256").hexdigest()


def private(c, uri):
    acl = c("acl", uri=uri)
    return acl.get("acl_mode") == "restricted" and acl["direct_entries"] == \
        acl["effective_entries"] == viking.PRIVATE["entries"]


def batch(c, root, uri, body, tags, *, previous=None):
    op = dict(uri=uri, mode="create", if_absent=True)
    if tags is not None:
        op["tags"] = tags
    try:
        op["content"] = body.decode()
    except UnicodeDecodeError:
        op["content_base64"] = base64.b64encode(body).decode()
    if previous:
        op.update(mode="replace", if_absent=False, expected_sha256=previous)
    if root.startswith("viking://resources/"):
        op["acl"] = viking.PRIVATE
    result = c("content/batch-write", dict(root_uri=root, operations=[op], wait=True,
               processing_mode="vectors_only", use_snapshot=root == viking.LIBRARY), timeout=120)
    ensure(result.get("updated" if previous else "created") == [uri]
           and result.get("vector_status") == "complete" and not result.get("failed"),
           "api.operation_failed")


def document(c, root, uri, checksum, tags, read, apply, writing):
    # OV persists the body before its direct ACL. A revoked author's folder
    # grants write access, so reserve a harmless marker and verify privacy
    # before committing any content or labels. CAS also handles lost replies.
    inbox = root == viking.INBOX
    managed = root in knowledge.ROOTS
    marker = ("<!-- cogniva-content-1 " + sha((uri + checksum).encode()) + " -->").encode()
    reserved = sha(marker) if inbox else None
    with knowledge.document_lock(uri):
        current = stat(c, uri)
        if current and current["isDir"]:
            return "conflicts"
        if current:
            actual = fingerprint(c, uri)
            if actual == checksum:
                attrs = c("fs/attrs", uri=uri)["attrs"]
                if sorted(attrs.get("tags") or []) != sorted(tags) or (managed and not private(c, uri)):
                    return "conflicts"
                return "skipped"
            if actual != reserved:
                return "conflicts"
        if apply:
            writing()
            if inbox:
                root = uri.rsplit("/", 1)[0]
                if not current:
                    batch(c, root, uri, marker, [])
                if not private(c, uri):
                    knowledge.mark_shared(c, uri, False)
                ensure(private(c, uri), "api.operation_failed")
            elif not managed and not stat(c, root):
                c("fs/mkdir", dict(uri=root))
            batch(c, root, uri, read(), tags, previous=reserved)
            ensure(fingerprint(c, uri) == checksum and (not managed or private(c, uri))
                   and sorted(c("fs/attrs", uri=uri)["attrs"].get("tags") or []) == sorted(tags),
                   "api.operation_failed")
    return "added"


ARCHIVE = archive.SESSIONS_URI


def archive_conflicts(c, entries, groups):
    # Only the archive identity has an associated raw log and ingest cursor.
    # Check siblings before merging a single missing file into an existing session.
    root = stat(c, ARCHIVE)
    if not root:
        return
    if not root["isDir"]:
        groups.update(dict.fromkeys(groups, True))
        return
    for session in groups:
        if not groups[session] and session not in entries and stat(c, ARCHIVE + "/" + session):
            groups[session] = True
    for path, entry in entries.items():
        session = path.split("/", 1)[0]
        if not path or groups.get(session) or path.rsplit("/", 1)[-1] in SIDECARS:
            continue
        uri = ARCHIVE + "/" + path
        old = stat(c, uri)
        if not old:
            continue
        if old["isDir"] != (entry["kind"] == "directory"):
            groups[session] = True
        elif not old["isDir"]:
            if fingerprint(c, uri) != entry["sha256"]:
                groups[session] = True
        else:
            offset = 0
            while True:
                page = c.ls(uri, limit=200, offset=offset)
                for item in page["result"]:
                    child = item["uri"].removeprefix(ARCHIVE + "/")
                    if child not in entries and child.rsplit("/", 1)[-1] not in SIDECARS:
                        groups[session] = True
                if groups.get(session) or not page.get("has_more"):
                    break
                ensure(page["result"], "api.operation_failed")
                offset += len(page["result"])


def merge(c, z, pkg, data, selected, apply, result, groups, writing, redirects):
    entries, records, dense, labels = data
    uri = pkg["uri"]
    base = uri.rsplit("/", 1)[1]
    skill = uri in (knowledge.SKILLS, "viking://user/owner/skills")
    shared = uri == knowledge.SKILLS
    docs = skill or uri in knowledge.ROOTS or uri.endswith("/resources/notebook")
    paths = defaultdict(list)
    vectors = None
    mixed = uri == f"viking://user/{c.user}/resources"
    if mixed and not {"history", "compiled"} <= selected:
        # An older combined package can also describe omitted children in
        # the root vector text, independently of the .abstract.md file.
        records.pop("", None)

    def count(state, path):
        result[state] += 1
        # Recheck at the point of use too. A late conflict must not admit
        # the matching raw log and cursor even if preflight had a match.
        if uri == ARCHIVE and state == "conflicts":
            if path == base:
                groups.update(dict.fromkeys(groups, True))
            else:
                groups[path.split("/", 1)[0]] = True
        if state == "conflicts" and len(result["items"]) < 20:
            result["items"].append(path.rsplit("/", 1)[-1][:100])

    if uri == ARCHIVE:
        archive_conflicts(c, entries, groups)
    any_blocked = uri == ARCHIVE and any(groups.values())
    if any_blocked:
        records.pop("", None)

    def include(p):
        if any_blocked:
            if p in SIDECARS:
                return False
            if groups.get(p.split("/", 1)[0]):
                if entries[p]["kind"] == "file" and p.rsplit("/", 1)[-1] not in SIDECARS:
                    count("conflicts", p)
                return False
        if mixed and p:
            if p in SIDECARS:
                return False
            if p.split("/")[0] == "reports":
                return "compiled" in selected
            return "history" in selected
        return True

    for p, entry in entries.items():
        if not p or not include(p):
            continue
        if docs:
            if entry["kind"] != "file" or p.rsplit("/", 1)[-1] in SIDECARS:
                continue
            root, target, tags = uri, uri + "/" + p, labels.get(p, [])
            if skill:
                # agent/skills is readable by every member. Keep portable
                # sources as searchable plain documents, never register them.
                if p.startswith(".skill-history/") or "/." in p:
                    continue
                original = stat(c, target)
                if original:
                    same = not original["isDir"] and fingerprint(c, target) == entry["sha256"]
                    count("skipped" if same else "conflicts", target)
                    continue
                root = viking.LIBRARY
                # Keep even nested attachments within recursive ls depth three
                # from viking://resources. The tag retains the full source path.
                source = "team" if shared else "owner"
                slug, _, leaf = p.partition("/")
                suffix = "" if leaf == "SKILL.md" else ".file-" + sha(p.encode())[:20]
                target = f"{RECOVERED}/{source}-{slug}{suffix}.md"
                tags = [knowledge.ORIGIN, "kind=reference", "by=owner", f"title=recovered-skills / {source} / {p}"]
                if shared and "api.migration_private_skills" not in result["warnings"]:
                    result["warnings"].append("api.migration_private_skills")
            valid(viking.path_ok(target, [root]))
            state = document(c, root, target, entry["sha256"], tags,
                             lambda: z.read(base + "/files/" + p), apply, writing)
            count(state, target)
            if skill and state != "conflicts" and redirects is not None:
                redirects[c.user, uri + "/" + p] = target
        else:
            paths[p.rpartition("/")[0]].append(p)

    def visit(p):
        nonlocal vectors
        if uri == ARCHIVE and p and groups.get(p.split("/", 1)[0]):
            return
        target = uri + "/" + p if p else uri
        entry = entries[p]
        directory = entry["kind"] == "directory"
        current = stat(c, target)
        if current:
            if current["isDir"] != directory:
                count("conflicts", p or base)
            elif directory:
                for child in paths[p]:
                    if child.rsplit("/", 1)[-1] not in SIDECARS:
                        visit(child)
            else:
                count("skipped" if fingerprint(c, target) == entry["sha256"] else "conflicts", p)
            return

        # Only include descendants selected by the caller. In a combined
        # export user/resources may also contain compiled session reports.
        branch = [p]
        for path in branch:
            branch.extend(paths[path])
        files = [k for k in branch if entries[k]["kind"] == "file"
                 and k.rsplit("/", 1)[-1] not in SIDECARS]
        if not files:
            return
        if apply:
            writing()
            if uri == viking.COMPILED:
                ensure(c("acl", uri=target.rsplit("/", 1)[0])["effective_entries"] ==
                       viking.PRIVATE["entries"], "api.object_denied")
            # A loose leaf below an existing resource/memory directory has
            # no new directory to import. Index it with a conditional create.
            parent = target.rsplit("/", 1)[0]
            if not directory and (uri == viking.COMPILED or "/resources/" in parent
                                  or "/memories/" in parent and target.endswith(".md")):
                batch(c, parent, target, z.read(base + "/files/" + p), None)
            else:
                if dense and vectors is None:
                    vectors = z.read(base + "/" + DENSE)
                data, _ = subtree(z, base, target, entries, records, vectors, p, branch)
                upload(c, target, data)
            for k in files:
                dest = uri + "/" + k
                ensure(fingerprint(c, dest) == entries[k]["sha256"], "api.operation_failed")
                if uri == viking.COMPILED:
                    ensure(c("acl", uri=dest)["effective_entries"] == viking.PRIVATE["entries"],
                           "api.object_denied")
        result["added"] += len(files)

    if paths:
        visit("")


def run(db, bundle, meta, scopes, *, apply=False, policy="skip", groups=None, writing=lambda: None, redirects=None):
    if groups is None:
        groups = {}
    ensure(policy == "skip", "api.invalid")
    result = dict(added=0, skipped=0, conflicts=0, items=[], warnings=[])
    try:
        valid(meta["format"] == "cogniva-content-1" and isinstance(meta["packages"], list))
        selected = set(scopes)
        valid(selected <= set(meta["scopes"]))
        seen, jobs = set(), []
        for pkg in meta["packages"]:
            role, uri = pkg["role"], pkg["uri"]
            resources = f"viking://user/{role}/resources"
            folder = (role not in viking.AGENTS and viking.path_ok(uri, [resources])
                      and uri.rsplit("/", 1)[0] == resources and uri != resources + "/reports")
            valid(role in viking.READERS and (folder or uri in roots(role)) and uri not in seen
                  and pkg["file"] == "ov/" + uri[9:].replace("/", "_") + ".ovpack"
                  and type(pkg["vectors"]) is bool)
            seen.add(uri)
            scope = "history" if folder else roots(role)[uri]
            valid(scope in meta["scopes"])
            mixed = uri == resources
            if scope in selected or (mixed and "compiled" in selected):
                jobs.append(pkg)
        clients = {}
        if groups and ARCHIVE not in seen:
            archive_conflicts(viking.Client("archive"), {}, groups)
        for pkg in jobs:
            with bundle.open(pkg["file"]) as source, zipfile.ZipFile(source) as z:
                data = inventory(bundle, pkg, z)
                role = pkg["role"]
                if role not in clients:
                    clients[role] = viking.Client(role)
                if not pkg["vectors"] and "api.backup_vectors" not in result["warnings"]:
                    result["warnings"].append("api.backup_vectors")
                merge(clients[role], z, pkg, data, selected, apply, result, groups, writing, redirects)
    except (KeyError, TypeError, ValueError, AttributeError, zipfile.BadZipFile, EOFError) as exc:
        raise Issue("api.backup_corrupt") from exc
    except (OSError, RuntimeError) as exc:
        raise Issue("api.operation_failed") from exc
    return result
