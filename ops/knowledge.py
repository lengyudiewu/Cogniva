"""Workspace views over OpenViking. Local receipts track recent submissions separately from native memory."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from http.client import IncompleteRead
import hashlib
import threading
import hmac
import json
import os
import re
import secrets
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler
import studio
import autolearn
from cabinet import same_binding
from studio import ensure
from locker import read, team_key, chat_routes, vault
from viking import LIBRARY, INBOX, COMPILED, AGENTS, PROFILES, PRIVATE, SHARED, Client, Direct, path_ok

KINDS=("reference","knowledge","report","experience")
ENDPOINTS={"openai":"https://api.openai.com/v1","deepseek":"https://api.deepseek.com",
           "openrouter":"https://openrouter.ai/api/v1"}
ORIGIN="origin=cogniva"
ROOTS=(LIBRARY,INBOX)
SKILLS="viking://agent/skills"

def model_mode(cfg):
    if "knowledgeMode" in cfg:return cfg["knowledgeMode"]
    # Before explicit follow existed, a selected model was a fixed binding.
    if "knowledge" in cfg:return "fixed" if cfg["knowledge"] else "off"
    return "follow" if cfg.get("active") and not cfg.get("model") else "off"

def extraction_route(item):
    if not item or not item.get("ref"):return None
    url=item.get("url") or ENDPOINTS.get(item.get("native"))
    if not url:return None
    u=urlsplit(url)
    if u.scheme=="https" and u.hostname and not (u.username or u.password or u.query or u.fragment) or url==os.getenv("TEST_MODEL"):
        return dict(item,url=url)

def studio_routes(cfg):
    routes=chat_routes(cfg)
    pinned=cfg.get("knowledge") or {}
    # A fixed model can outlive its original chat role. Validate the saved
    # credential binding without adding private knowledge models to chat.
    if model_mode(cfg)=="fixed" and pinned.get("ref"):
        ref=cfg.get("refs",{}).get(pinned["ref"],{})
        native=pinned.get("native")
        if (native and ref.get("native")==native and ENDPOINTS.get(native)==pinned.get("url")
            or not native and ref.get("url") and ref["url"]==pinned.get("url")):
            item=pinned.copy()
            if native:item.pop("url")
            routes.update(chat_routes(dict(model=item)))
    return {alias:m for alias,item in routes.items() if (m:=extraction_route(item))}

def exclude_embeddings(db,choices):
    # A verified embedding route cannot be used to compile conversations.
    if choices and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='embedding_routes'").fetchone():
        for (binding,) in db.execute("SELECT DISTINCT binding FROM embedding_routes"):
            item=json.loads(binding)
            alias="kv-"+item["cabinet"]
            current=choices.get(alias)
            if current and all(current[k]==item[k] for k in ("url","id")):
                choices.pop(alias)
    return choices

def compatible(cfg,db):
    import cabinet
    choices=exclude_embeddings(db,cabinet.available_models(db,'knowledge'))
    choices.update(studio_routes(cfg))
    return choices

def settings(db):
    cfg=studio.config(db)
    choices=compatible(cfg,db)
    active=cfg.get("knowledge")
    mode=model_mode(cfg)
    selected=next((alias for alias,m in choices.items() if same_binding(m,active)),"")
    can_follow=bool(cfg.get("active") and extraction_route(cfg.get("model")))
    incompatible=bool(mode=="follow" and cfg.get("active") and cfg.get("model") and not can_follow)
    return dict(**autolearn.display(dict(cfg,knowledge=choices.get(selected,active))),documentSearch=cfg.get("documentSearch","combined"),
                ready=bool(read("knowledge-ready.json")),assistant=bool(cfg.get("active")),
                learning=cfg.get("learning",[]),recall=cfg.get("recall",[]),models=[dict(key=alias,name=m["id"],provider=m.get("provider",""),
                    label=cfg.get("refs",{}).get(m.get("ref"),{}).get("label","")) for alias,m in choices.items()],
                model=selected,modelId=active["id"] if selected else "",mode=mode,incompatible=incompatible,
                canFollow=can_follow,paused=bool(not selected and (active or mode=="follow" and cfg.get("model"))))

def set_extraction(cfg,mode,chosen):
    if cfg.get("knowledge") and not same_binding(chosen,cfg["knowledge"]):
        import archive
        if archive.state()["enabled"]:archive.switch(False)
    cfg.update(knowledgeMode=mode,knowledge=chosen)

def follow_main(cfg):
    if model_mode(cfg)=="follow":
        set_extraction(cfg,"follow",extraction_route(cfg.get("model")) if cfg.get("active") else None)

def current_config(db,before):
    # Only lock after any slow provider checks. Do not overwrite independently
    # changed learning/search/profile fields with the earlier snapshot.
    if not db.in_transaction:db.execute("BEGIN IMMEDIATE")
    current=studio.config(db)
    ensure(all(current.get(k)==before.get(k) for k in
               ("knowledge","knowledgeMode","active","model","routes","refs")),"api.connection_changed")
    return current

def configure_extraction(db,cfg,data):
    before=dict(cfg)
    if "refs" in cfg:before["refs"]=cfg["refs"].copy()
    mode=data.get("mode")
    ensure(mode in ("follow","fixed","off"),"api.model_role")
    chosen=None
    if mode=="follow":
        ensure(cfg.get("active"),"api.enable")
        chosen=extraction_route(cfg.get("model"))
        ensure(chosen,"api.extraction_incompatible")
    elif mode=="fixed":
        if data.get("reuse"):
            chosen=compatible(cfg,db).get(data["reuse"])
            ensure(chosen,"api.model_gone")
            if "cabinet" in chosen and not same_binding(chosen,cfg.get("knowledge")):
                import cabinet
                current,key=cabinet.model_binding(db,chosen["cabinet"],"knowledge")
                ensure(same_binding(current,chosen),"api.model_gone")
                studio.verify_compatible(current["url"],current["id"],key)
        else:
            # Reuse endpoint-scoped OpenBao references and the same test request.
            chosen=studio.model(db,cfg,data)
    try:current=current_config(db,before)
    except studio.Issue:
        # Only this request's new reference can be orphaned by a rejected save.
        if (chosen and chosen.get("ref") and mode=="fixed" and not data.get("reuse")
                and not data.get("ref") and chosen["ref"] not in before.get("refs",{})
                and chosen["ref"] not in studio.config(db).get("refs",{})):
            studio.vault(chosen["ref"],erase=True)
        raise
    if "refs" in cfg:current["refs"]=cfg["refs"]
    if chosen and "cabinet" in chosen:
        ensure(exclude_embeddings(db,{"kv-"+chosen["cabinet"]:chosen}),"api.model_gone")
    set_extraction(current,mode,chosen)
    studio.save(db,current)
    cfg.clear()
    cfg.update(current)  # The caller renders its response from this object.

def configure(db,data):
    cfg=studio.config(db)
    requested=data.get("model","")
    chosen=compatible(cfg,db).get(requested)
    ensure(not requested or chosen,"api.model_gone")
    cfg=current_config(db,cfg)
    if chosen and "cabinet" in chosen:
        ensure(exclude_embeddings(db,{"kv-"+chosen["cabinet"]:chosen}),"api.model_gone")
    managed="autoLearning" in cfg
    recall=[] if managed else [p for p in PROFILES if data.get(p)=="1"]
    ensure(not recall or (chosen and cfg.get("active") and read("knowledge-ready.json")),"api.knowledge_model")
    previous=cfg.get("recall",[])
    if not same_binding(chosen,cfg.get("knowledge")):
        cfg["knowledgeMode"]="fixed" if chosen else "off"
        import archive
        if archive.state()["enabled"]:archive.switch(False)
    learning=[a for a in AGENTS if data.get("learn_"+a)=="1"]
    if managed:
        learning=list(AGENTS) if cfg["autoLearning"] else []
    else:ensure(not learning or (chosen and read("knowledge-ready.json")),"api.knowledge_model")
    cfg.update(knowledge=chosen,recall=recall,learning=learning)
    if previous!=recall and cfg.get("active"):
        studio.activate(db,cfg)
    else:
        studio.save(db,cfg)
    return settings(db)

def inference(env,start,connect):
    # OpenViking stays on the private network. A fixed path, pinned credential/endpoint
    # pair and a separate service token prevent this from becoming a generic proxy.
    def fail(status):
        start(status,[("Content-Type","application/json")])
        return [b'{"error":{"message":"Knowledge model unavailable"}}']
    auth=env.get("HTTP_AUTHORIZATION","").encode()
    if env["REQUEST_METHOD"]!="POST" or not auth.startswith(b"Bearer "):
        return fail("403 Forbidden")
    if not hmac.compare_digest(auth,("Bearer "+team_key("ov-inference")).encode()):
        try:valid=hmac.compare_digest(auth,("Bearer "+vault("ov-compile")).encode())
        except HTTPError:valid=False
        if not valid:return fail("403 Forbidden")
    n=int(env.get("CONTENT_LENGTH") or 0)
    if not 0<n<4000000:return fail("413 Content Too Large")
    with connect() as db:
        cfg=studio.config(db)
        route=cfg.get("knowledge")
        if not route:return fail("503 Service Unavailable")
    request=json.loads(env["wsgi.input"].read(n))
    if not isinstance(request,dict) or not isinstance(request.get("messages"),list):
        return fail("400 Bad Request")
    with connect() as db:
        cfg=studio.config(db)
        if not same_binding(route,cfg.get("knowledge")):return fail("503 Service Unavailable")
        if "cabinet" in route:
            import cabinet
            try:
                active,key=cabinet.model_binding(db,route["cabinet"],"knowledge")
            except (studio.Issue,HTTPError):
                return fail("503 Service Unavailable")
            if not same_binding(active,route) or not exclude_embeddings(db,{"kv-"+route["cabinet"]:route}):
                return fail("503 Service Unavailable")
        else:
            if route not in studio_routes(cfg).values():return fail("503 Service Unavailable")
            key=vault(route["ref"])
    request["model"]=route["id"]
    endpoint=route["url"]+"/chat/completions"
    req=Request(endpoint,json.dumps(request,ensure_ascii=False).encode(),
                {"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    try:
        result=build_opener(ProxyHandler({}),Direct()).open(req,timeout=120)
    except HTTPError as e:
        return fail("429 Too Many Requests" if e.code==429 else "502 Bad Gateway")
    except OSError:
        return fail("502 Bad Gateway")
    start("200 OK",[("Content-Type",result.headers.get_content_type()),("Cache-Control","no-store")])
    def body():
        # Forward the response as-is. Keep only a bounded in-memory copy until
        # the last usage receipt can be read. Never persist model text in metrics.
        tail=bytearray()
        with result:
            while block:=result.read1(16384):
                tail.extend(block)
                if len(tail)>1048576:del tail[:-262144]
                yield block
        try:
            import meter
            if request.get("stream"):
                usage=None
                for line in reversed(tail.splitlines()):
                    if line.startswith(b"data:") and b'"usage"' in line:
                        usage=json.loads(line[5:]).get("usage")
                        if usage:break
            else:usage=json.loads(tail).get("usage")
            if usage:
                with connect() as db:meter.record(db,"knowledge",route["id"],usage,endpoint=route["url"])
        except (ValueError,AttributeError,TypeError):pass
    return body()

def clean_title(name):
    name=name.strip()
    ensure(0<len(name)<=70 and len(name.encode())<=210 and not re.search(
        r'[\\/:*?"<>|%#\[\]\x00-\x1f\x7f]',name) and not name.startswith(".") and
        not name.endswith("."),"api.knowledge_title")
    return name

# OV 0.5.10 supports conditional content replacement, but not conditional
# ACL PUT. Serialize this web process's writes and reads of the same document.
_DOC_LOCKS=tuple(threading.Lock() for _ in range(64))

def document_key(uri):
    return re.sub(r"\s+","_",uri)

def document_lock(uri):
    return _DOC_LOCKS[hash(document_key(uri))%len(_DOC_LOCKS)]

@lru_cache(maxsize=4096)
def document_epoch(key):
    # An old private confirmation must not work after share -> revoke, even
    # when OV did not advance the content version. Eviction requires a refresh.
    return [secrets.token_hex(16)]

def check_document(old,d):
    ensure(old.get("documentTag") and old["documentTag"]==d.get("documentTag"),"api.object_conflict")

def mark_shared(c,uri,share):
    document_epoch(document_key(uri))[0]=secrets.token_hex(16)
    result=c("acl",dict(uri=uri,**(SHARED if share else PRIVATE)),method="PUT")
    expected=SHARED if share else PRIVATE
    ensure(result.get("acl_mode")=="restricted" and
           sorted(result["effective_entries"],key=str)==sorted(expected["entries"],key=str),"api.operation_failed")

# These are portable, agent-authored notes, not a copy of the platform's local
# configuration. The gateway supplies the identity. Never accept a caller's URI.
NOTE_TYPES=("persona","memory","experience","skill","counterexample")

def notebook(role,name,data):
    import archive,hashlib
    ensure(role in AGENTS,"api.unauthorized")
    root=shelves(role)["notebook"]
    c=Client(role)
    if name=="notebook_list":
        page=data.get("page","1")
        ensure(re.fullmatch(r"[1-9][0-9]{0,4}",page),"api.invalid")
        try:
            items=c.ls(root,offset=(int(page)-1)*20,limit=20,sort_by="mtime",sort_order="desc")
        except HTTPError as exc:
            if exc.code!=404:raise
            return dict(items=[],more=False)
        rows=[]
        for row in items["result"]:
            if not path_ok(row.get("uri"),[root]):continue
            ident=row["uri"][len(root)+1:]
            if not re.fullmatch(r"[0-9a-f]{64}\.md",ident):continue
            item=record(row,role)
            rows.append(dict(id=ident[:-3],title=item["title"],kind=item["kind"],time=item["time"]))
        return dict(items=rows,more=items["has_more"])
    if name=="notebook_read":
        ident=data["id"]
        ensure(re.fullmatch(r"[a-f0-9]{64}",ident),"api.object_denied")
        uri=root+"/"+ident+".md"
        return dict(id=ident,text=c.read(uri))
    ensure(name=="notebook_save" and data["kind"] in NOTE_TYPES,"api.invalid")
    title=clean_title(data["title"])
    body=data["text"].strip()
    ensure(body and len(body)<=16000 and not archive.SENSITIVE.search(title+"\n"+body),"api.invalid")
    # Append independent observations. Identical retries converge on a single record.
    kind=data["kind"]
    ident=hashlib.sha256(json.dumps([role,kind,title,body],ensure_ascii=False).encode()).hexdigest()
    uri=root+"/"+ident+".md"
    try:
        c("content/write",dict(uri=uri,mode="create",content=body,wait=True,processing_mode="vectors_only",
             tags=["kind="+kind,"by="+role,"title="+title]),timeout=75)
    except HTTPError as exc:
        if exc.code not in (400,409) or c.read(uri)!=body:raise
    return dict(id=ident,kind=kind,title=title)

def literal_documents(c,opts,offset):
    # Owner-only resource search. Native grep honors ACLs and tags. Never send
    # the query to an embedding provider, even on a timeout or an empty page.
    targets=opts["target_uri"]
    roots=targets if isinstance(targets,list) else [targets]
    tags=opts["tags"]
    found=c("search/grep",dict(uri=targets,pattern=re.escape(opts["query"]),
            files_with_matches=True,case_insensitive=True,tags=tags),timeout=8)
    paths=sorted({u for u in found.get("files",[]) if path_ok(u,roots) and u.endswith(".md")})
    rows=[]
    for uri in paths[offset:opts["limit"]]:
        try:
            current=(c("fs/attrs",uri=uri,timeout=2).get("attrs") or {}).get("tags",[])
        except HTTPError as exc:
            if exc.code in (403,404):continue
            raise
        if set(tags).issubset(current):rows.append(dict(uri=uri,tags=current))
    return rows

def document_search(c,opts,*,shared=False,offset=0,info=None):
    if info is None:info={}
    # Use the native index for semantic results, plus literal hits in the body.
    # Members may read individual shared documents without access to their parents.
    targets=opts["target_uri"]
    roots=targets if isinstance(targets,list) else [targets]
    limit=opts["limit"]
    query=opts["query"]
    # Varying top-k between pages changes the ordering of ties in the native
    # vector backend. Keep the existing search cap fixed, never fetch bodies.
    hits=c("search/find",dict(opts,level=2,limit=36 if shared else 500))["resources"]
    if len(hits)>=(36 if shared else 500):info["partial"]=True
    denied={r.get("uri") for r in hits if r.get("access")=="denied"}
    hits.sort(key=lambda r:(-float(r.get("score") or 0),r["uri"]))
    candidates={r["uri"]:r for r in hits if r.get("level")==2 and r["uri"] not in denied and path_ok(r.get("uri"),roots)}
    if len(query)<2 or (shared and not candidates):return list(candidates.values())[:limit]
    scope=list(candidates) if shared else targets
    try:
        matches=c("search/grep",dict(uri=scope,pattern=re.escape(query),files_with_matches=True,
                  case_insensitive=True,tags=opts.get("tags")),timeout=2)
    except HTTPError as exc:
        info["partial"]=True
        if exc.code==403:return []
        if exc.code not in (400,404):raise
        matches={}
    except TimeoutError:
        info["partial"]=True
        matches={}
    exact=sorted({u for u in matches.get("files",[]) if path_ok(u,roots) and u.endswith(".md")
                  and u not in denied and (not shared or u in candidates)})
    # Fetch native tags only for exact hits on this page outside the semantic window.
    missing=[u for u in exact[offset:limit] if u not in candidates]
    if missing:
        extra=c("search/find",dict(opts,target_uri=missing,limit=len(missing)))["resources"]
        denied.update(r.get("uri") for r in extra if r.get("access")=="denied")
        exact=[u for u in exact if u not in denied]
        candidates.update({r["uri"]:r for r in extra if r["uri"] in missing and r["uri"] not in denied and r.get("level")==2})
    order=dict.fromkeys(exact+list(candidates))
    return [candidates.get(u,dict(uri=u,level=2)) for u in list(order)[:limit]]

# Only explicit observations are sent here. Native Hermes and Codex ingestion
# own their full transcripts. Never create a second transcript for a team task.
_TASK_LOCKS={actor:threading.Lock() for actor in AGENTS}

def shared_source(c,uri):
    # Always check the native ACL with the caller's current identity. The
    # author comes from the immutable submission path, never an MCP argument.
    if path_ok(uri,[SKILLS]):
        text=skill_info(c,SKILLS,uri)["content"]
        kind,author="skill","owner"
    else:
        ensure(path_ok(uri,ROOTS) and uri.endswith(".md"),"api.object_denied")
        author="owner"
        if path_ok(uri,[INBOX]):
            author=uri[len(INBOX)+1:].split("/")[0]
            ensure(author in AGENTS,"api.object_denied")
        text=c.read(uri)
        kind="document"
    return dict(uri=uri,content=text,author=author,kind=kind,
                sha256=hashlib.sha256(text.encode()).hexdigest())

def citation(c,uri,digest):
    ensure(re.fullmatch("[a-f0-9]{64}",digest),"api.invalid")
    row=shared_source(c,uri)
    ensure(hmac.compare_digest(digest,row["sha256"]),"api.object_conflict")
    return {k:row[k] for k in ("uri","author","sha256")}

def codex_source(db,ref):
    # desktop.wake verifies company, assignee and run before saving team
    # assignments. Never infer a link from similar text or a previous device.
    import archive
    rows=db.execute("""SELECT j.device,j.issue,j.number,j.id,j.run,j.thread,d.feed,j.state,j.origin
        FROM jobs j JOIN desktop d ON j.device=d.fingerprint
        WHERE d.slot=1 AND j.kind='send' AND ? IN (j.thread,j.issue,j.number,j.id,j.run)
        ORDER BY (j.origin='team') DESC LIMIT 2""",(ref,)).fetchall()
    if not rows or rows[0][-1]!="team":
        # A stale device's known alias must not silently become a fresh free-form task.
        foreign=db.execute("""SELECT 1 FROM jobs WHERE origin='team' AND kind='send'
            AND ? IN (thread,issue,number,id,run) LIMIT 1""",(ref,)).fetchone()
        ensure(not foreign,"api.object_conflict")
        return None,(),False
    ensure(len(rows)==1,"api.object_conflict")
    device,issue,number,job,run,sid,generation,state,_=rows[0]
    if (generation and generation==archive.active_generation() and state in ("queued","working","syncing") or
        sid and archive.ID.fullmatch(sid) and archive.path(sid).is_file()):
        return None,(),True
    ensure(device and issue and re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}",issue),
           "api.object_conflict")
    aliases=tuple(dict.fromkeys(a for a in (issue,number,job,run,sid) if a))
    return (device,issue.lower()),aliases,False

def task_session(role,ref):
    return "cv-task-"+hashlib.sha256((role+"\n"+ref).encode()).hexdigest()[:40]

def existing_session(c,sid):
    try:state=c("sessions/"+sid)
    except HTTPError as exc:
        if exc.code!=404:raise
        return None
    ensure(isinstance(state,dict) and all(type(state.get(k)) is int and state[k]>=0
           for k in ("commit_count","message_count")),"api.object_conflict")
    return state

def resolve_task(db,c,role,ref,identity,aliases):
    if not identity:
        sid=task_session(role,ref)
        return sid,existing_session(c,sid)
    # A separate hash domain prevents any caller-supplied reference from
    # selecting a device-scoped task. The device fingerprint never leaves web.
    sid=task_session("codex-team",json.dumps(identity,separators=(",",":")))
    state=existing_session(c,sid)
    if state is not None and state["commit_count"]:return sid,state
    # Older versions hashed the supplied reference, including display numbers.
    # Continue an unambiguous old session in place. Never resubmit if a lookup
    # failed, multiple traces exist, or that alias also belonged to another job.
    # A read-only or paused new trace can coexist with a submission from an
    # older worker. Preserve both, but never advance either on ambiguity.
    previous=(sid,state) if state is not None else None
    for alias in aliases:
        old=task_session(role,alias)
        state=existing_session(c,old)
        if state is None:continue
        owners=db.execute("""SELECT device,lower(issue),origin FROM jobs WHERE kind='send'
            AND ? IN (thread,issue,number,id,run) LIMIT 2""",(alias,)).fetchall()
        ensure(previous is None and len(owners)==1 and tuple(owners[0])==(*identity,"team"),
               "api.object_conflict")
        previous=(old,state)
    return previous or (sid,None)

def route_active(db,cfg,route):
    # Check just the selected grant, without resolving unrelated secrets.
    if "cabinet" in route:
        import cabinet
        try:active,_=cabinet.model_binding(db,route["cabinet"],"knowledge")
        except (studio.Issue,HTTPError):return False
        return same_binding(active,route) and bool(exclude_embeddings(db,{"kv-"+route["cabinet"]:route}))
    return route in studio_routes(cfg).values()

def learning_state(db,cfg,ready):
    # Inspect the active binding only. The workspace tool must not enumerate
    # unrelated credentials. Reading existing experiences does not use the LLM.
    on=bool(cfg.get("autoLearning"))
    route=cfg.get("knowledge")
    can_recall=bool(on and ready and route)
    return dict(automatic=on,experienceRecall=can_recall,
                extractionPaused=on and not (can_recall and route_active(db,cfg,route)),
                documentSearch=cfg.get("documentSearch","combined"))

def learning(db,role,name,d):
    ensure(role in AGENTS,"api.unauthorized")
    initial=studio.config(db)
    route=initial.get("knowledge")
    if not route or role not in initial.get("learning",[]):return dict(enabled=False)
    def enabled():
        cfg=studio.config(db)
        if role not in cfg.get("learning",[]) or autolearn.ticket(cfg)!=autolearn.ticket(initial):return False
        return route_active(db,cfg,route)
    roots=shelves(role)
    memory=roots["memory"]
    if name=="learning_find":
        if not enabled():return dict(enabled=False)
        targets=[memory,roots["peers"],roots["skills"]]
        results=Client(role)("search/find",dict(query=d["query"][:600],target_uri=targets,level=2,limit=12))
        rows=[]
        for kind in ("memories","skills","resources"):
            for item in results.get(kind,[]):
                uri=item.get("skill_md_uri") or item.get("uri")
                if item.get("access")=="denied" or not readable_memory(roots,uri):continue
                rows.append(dict(uri=uri,kind=record(dict(item,uri=uri),role)["kind"],score=item.get("score")))
        return dict(enabled=True,items=rows) if enabled() else dict(enabled=False)
    if name=="learning_read":
        uri=d["uri"]
        ensure(readable_memory(roots,uri),"api.object_denied")
        if not enabled():return dict(enabled=False)
        c=Client(role)
        text=skill_info(c,roots["skills"],uri)["content"] if path_ok(uri,[roots["skills"]]) else c.read(uri)
        return dict(uri=uri,content=text) if enabled() else dict(enabled=False)
    ensure(name in ("experience_apply","task_outcome"),"api.invalid")
    import archive
    ensure(not archive.SENSITIVE.search("\n".join(d.values())),"api.archive_secret")
    ref=d["reference"].strip()
    ensure(0<len(ref)<=180,"api.invalid")
    # Chat and ingestion IDs must never become a second task transcript.
    if (ref.startswith(("viking://","cv-task-","cv-auto-")) or
        role=="hermes" and re.fullmatch("cogniva-[0-9a-f]{24}",ref)):
        return dict(status="automatic_source")
    if autolearn.excluded(*d.values()):return dict(status="excluded")
    if name=="experience_apply":
        uri=d["uri"]
        if path_ok(uri,[memory+"/experiences"]):
            ensure(uri.endswith(".md") and "sha256" not in d,"api.object_denied")
        else:
            ensure(path_ok(uri,[*ROOTS,SKILLS]) and d.get("sha256"),"api.object_denied")
    with _TASK_LOCKS[role]:
        if not enabled():return dict(enabled=False)
        source=codex_source(db,ref) if role=="codex" else (None,(),False)
        identity,aliases,automatic=source
        if automatic:return dict(status="automatic_source")
        def current(*,before_commit=False):
            if not enabled() or role=="codex" and codex_source(db,ref)!=source:return False
            if before_commit and identity:
                # A legacy worker can finish during our batch write.
                active,latest=resolve_task(db,client,role,ref,identity,aliases)
                ensure(active==sid and latest is not None and not latest["commit_count"],"api.object_conflict")
                return enabled() and codex_source(db,ref)==source
            return True
        client=Client(role)
        sid,state=resolve_task(db,client,role,ref,identity,aliases)
        if not current():return dict(enabled=False)
        result=task_record(client,sid,state,name,d,current)
        if name=="task_outcome" and initial.get("autoLearning"):
            autolearn.record(db,role,"outcome",ref+" · "+d["task"],result)
        return result

def readable_memory(roots,uri):
    if not path_ok(uri,[roots["memory"],roots["peers"],roots["skills"]]) or not uri.endswith(".md"):
        return False
    if path_ok(uri,[roots["peers"]]):
        # A peer may also have private resources. Never expose them as memories.
        return bool(re.fullmatch(r"[^/]+/memories/.+\.md",uri[len(roots["peers"])+1:]))
    if path_ok(uri,[roots["skills"]]):
        return uri.endswith("/SKILL.md") and uri[len(roots["skills"])+1:].count("/")==1
    return True

def task_record(c,sid,state,name,d,enabled):
    path="sessions/"+sid
    if state is None:
        # Native task sessions wait for an explicit outcome even across idle
        # scans/restarts. A task summary is not a live contact message.
        c("sessions",dict(session_id=sid,memory_policy=dict(peer=dict(enabled=False),
          working_memory=dict(enabled=False),memory_types=["experiences","entities"]),
          auto_commit_policy=dict(pending_token_threshold=0,message_count_threshold=0,idle_timeout_seconds=0)))
        state=c(path)
    if state["commit_count"]:return dict(status="already_submitted",session=sid)
    count=state["message_count"]
    tool=None
    if count:
        rows=c(path+"/context")["messages"]
        ensure(len(rows)==count and count in (2,3) and rows[0]["parts"][0].get("text")==d["task"],"api.object_conflict")
        if rows[1]["parts"][0]["type"]=="tool":
            tool=rows[1]["parts"][0]
            ensure(tool.get("tool_name")=="openviking_read","api.object_conflict")
            uri=tool["tool_input"]["uri"]
            if name=="task_outcome" and path_ok(uri,[*ROOTS,SKILLS]):
                citation(c,uri,tool["tool_output"])
        if not tool or count==3:
            ensure((tool or count==2) and name=="task_outcome" and
                   rows[-1]["parts"][-1].get("text")==d["result"],"api.object_conflict")
    if name=="experience_apply":
        uri=d["uri"]
        # Shared reads are verified, but the transcript holds a digest only.
        # The native ACL is checked again on every retry and before commit.
        if "sha256" in d:
            reply=citation(c,uri,d["sha256"])
            output=reply["sha256"]
        else:
            import archive
            output=c.read(uri)
            ensure(isinstance(output,str) and not archive.SENSITIVE.search(output),"api.archive_secret")
            reply=dict(uri=uri,content=output)
        if not enabled():return dict(enabled=False)
        if tool:
            ensure(tool["tool_input"]["uri"]==uri and tool["tool_output"]==output,"api.object_conflict")
        else:
            part=dict(type="tool",tool_id=sid,tool_name="openviking_read",tool_input=dict(uri=uri),
                      tool_output=output,tool_status="completed")
            c(path+"/messages/batch",dict(messages=[dict(role="user",content=d["task"]),
                                                   dict(role="assistant",parts=[part])]))
        return dict(reply,session=sid)
    if not enabled():return dict(enabled=False)
    if not count or (tool and count==2):
        messages=[] if count else [dict(role="user",content=d["task"])]
        messages.append(dict(role="assistant",content=d["result"]))
        c(path+"/messages/batch",dict(messages=messages))
    if tool and count==2 and path_ok(uri,[*ROOTS,SKILLS]):
        citation(c,uri,tool["tool_output"])
    if not enabled(before_commit=True):return dict(enabled=False)
    result=c(path+"/commit",dict(enable_working_memory=False))
    return dict(status=result["status"],task=result.get("task_id"),session=sid)


def collaborate(role,name,data):
    ensure(role in AGENTS,"api.unauthorized")
    client=Client(role)
    if name=="knowledge_find":
        rows=document_search(client,dict(query=data["query"].strip()[:600],target_uri=list(ROOTS),
                             limit=12,tags=[ORIGIN]),shared=True)
        docs=[dict(uri=r["uri"],title=record(r,role)["title"],score=r.get("score")) for r in rows]
        # Small native pages can stall on tied scores. Use one bounded semantic
        # request with the caller's ACL, then cap readable skill paths locally.
        matches=client("skills/find",dict(target_uri=SKILLS,query=data["query"].strip()[:600],limit=32))
        skills=[dict(uri=r["skill_md_uri"],title=r["name"],kind="skill",score=r.get("score"))
                for r in matches["skills"] if r.get("access")!="denied" and skill_path(SKILLS,r.get("skill_md_uri"))]
        return docs+skills[:4]
    if name=="knowledge_read":
        return shared_source(client,data.get("uri",""))
    import archive
    kind=data["kind"]
    ensure(name=="knowledge_share" and kind in (*KINDS,"counterexample","skill"),"api.invalid")
    ensure(not archive.SENSITIVE.search("\n".join(data.values())) and
           not any(re.search(r"viking://(?:user|~)/",v,re.I) for v in data.values()),"api.archive_secret")
    display=clean_title(data["title"])
    # Match OV normalize_storage_path_segments after rejecting unsafe titles.
    # Keep the display tag and require the exact destination before ACL changes.
    uri=INBOX+"/"+role+"/"+re.sub(r"\s+","_",display)+".md"
    body=data["text"]
    source=data.get("source")
    evidence=data.get("evidence","").strip()
    ensure(bool(source)==bool(data.get("sha256")) and (kind!="counterexample" or source)
           and (evidence or not source and kind not in ("counterexample","skill")),"api.invalid")
    # Keep the link and independent evidence in the portable document. Never
    # copy the source or inherit its ACL. Guides are text, not installations.
    if evidence:
        header=[f"{kind} · {role}"]
        if source:
            ref=citation(client,source,data["sha256"])
            header.extend([f"Source ({ref['author']}): {source}",f"SHA-256: {ref['sha256']}"])
        body="\n".join(header)+"\n\n"+body+"\n\nEvidence\n"+evidence
    category={"counterexample":"experience","skill":"reference"}.get(kind,kind)
    tags=[ORIGIN,"kind="+category,"by="+role,"title="+display]
    with document_lock(uri):
        return publish_submission(client,uri,body,tags)

def publish_submission(client,uri,body,tags):
    # Only a successful fresh create may grant access. A duplicate after
    # withdrawal must never re-share a previously private item.
    try:
        created=client("content/write",dict(uri=uri,content=body,mode="create",wait=True,
                                   processing_mode="vectors_only",tags=tags),timeout=70)
    except HTTPError as exc:
        # Once shared the sender may only have read access. Even on a write
        # denial, a replay requires an exact, readable document and tags.
        if exc.code not in (400,403,409) or client.read(uri)!=body:raise
        attrs=client("fs/attrs",uri=uri).get("attrs") or {}
        ensure(set(tags).issubset(attrs.get("tags") or []),"api.object_conflict")
        return dict(uri=uri,status="already_exists")
    ensure(created["uri"]==uri,"api.object_denied")
    mark_shared(Client(),uri,True)
    return {"uri":uri,"shared":True}


def title(uri):
    return re.sub(r"\.(md|txt)$","",uri.rsplit("/",1)[-1],flags=re.I)

def record(row,role):
    uri=row["uri"]
    tags=dict(t.split("=",1) for t in row.get("tags",[]) if "=" in t)
    kind=tags.get("kind","reference")
    if role in AGENTS and uri.startswith("viking://user/"+role+"/resources/notebook/"):
        kind=kind if kind in NOTE_TYPES else "memory"
    elif uri.startswith("viking://user/"):
        kind="experience" if re.search("/(experiences|cases|trajectories)/",uri) else "memory"
    if uri.startswith("viking://agent/skills/") or "/skills/" in uri:kind="skill"
    if uri.startswith(COMPILED+"/"):kind="report" if path_ok(uri,[COMPILED+"/briefing"]) else "knowledge"
    if "/sessions/" in uri:kind="session"
    if uri.startswith("viking://user/") and ("/peers/" in uri or "/memories/entities/" in uri):kind="entity"
    if kind=="skill" and uri.endswith("/SKILL.md"):
        tags["title"]=uri.split("/")[-2]
    return dict(uri=uri,title=tags.get("title",title(uri)),time=row.get("modTime",""),kind=kind,
                author=tags.get("by",role),folder=bool(row.get("isDir")) and kind!="session",role=role)

def shelves(role):
    if role=="owner":
        return dict(all="viking://resources",memory="viking://user/owner/memories/experiences",
                    briefing=COMPILED+"/briefing",library=LIBRARY,notes=INBOX,skills=SKILLS,
                    wiki=COMPILED+"/wiki",analysis=COMPILED+"/analysis",graph=COMPILED+"/graph/entities")
    if role in AGENTS:
        root="viking://user/"+role
        return dict(notebook=root+"/resources/notebook",memory=root+"/memories",
                    skills=root+"/skills",peers=root+"/peers",sessions=root+"/sessions")
    ensure(role in (*PROFILES,"archive"),"api.invalid")
    root="viking://user/"+role
    return dict(memory=root+"/memories",peers=root+"/peers",sessions=root+"/sessions",skills=root+"/skills")

def allowed(role,uri):
    choices=shelves(role)
    if role=="owner" and path_ok(uri,["viking://user/owner/memories/trajectories"]):
        return uri.endswith(".md")
    return path_ok(uri,[v for k,v in choices.items() if k!="all"])

def page_args(data):
    size=int(data.get("size","20"))
    page=int(data.get("page","1"))
    ensure(1<=page<=100000 and size in (10,20,50,100),"api.invalid")
    return size,(page-1)*size

def bookmarks(db):
    db.execute("""CREATE TABLE IF NOT EXISTS library_stars(
        role TEXT NOT NULL,uri TEXT NOT NULL,ts INTEGER NOT NULL,
        label TEXT,category TEXT,author TEXT,PRIMARY KEY(role,uri))""")
    fields={col[1] for col in db.execute("PRAGMA table_info(library_stars)")}
    for field in ("label","category","author"):
        if field not in fields:db.execute("ALTER TABLE library_stars ADD COLUMN "+field+" TEXT")
    db.execute("CREATE INDEX IF NOT EXISTS stars_by_time ON library_stars(ts DESC,uri,role)")

def pin_rows(db,rows):
    if not rows:return
    by_key={(r["role"],r["uri"]):r for r in rows}
    sql="SELECT role,uri FROM library_stars WHERE uri IN ("+",".join("?" for _ in rows)+")"
    for scope,uri in db.execute(sql,[r["uri"] for r in rows]):
        if (scope,uri) in by_key:by_key[(scope,uri)]["starred"]=True

def visible_message(line):
    try:
        msg=json.loads(line)
    except (TypeError,ValueError):
        return None
    if not isinstance(msg,dict) or msg.get("role") not in ("user","assistant"):
        return None
    parts=msg.get("parts")
    if not isinstance(parts,list):return None
    body="\n".join(p["text"] for p in parts if isinstance(p,dict) and p.get("type")=="text"
                   and isinstance(p.get("text"),str) and p["text"])
    if body.strip():
        return dict(role=msg["role"],text=body,time=msg.get("created_at") or msg.get("timestamp"))


def session_caption(text):
    return " ".join(text.split())[:96]


def session_lines(c,uri,segment,offset,limit,*,timeout=25):
    src=uri+("/history/"+segment if segment else "")+"/messages.jsonl"
    try:
        return c("content/read",uri=src,raw="true",offset=offset,limit=limit,timeout=timeout).splitlines()
    except HTTPError as e:
        if e.code!=404:raise
        return []


def session_preview(c,row):
    # Native archived messages are the most stable source for a title.
    uri=row["uri"]
    row["title"]=""
    try:
        parts=c.raw("fs/ls",uri=uri+"/history",simple="true",limit=1,sort_by="name",sort_order="asc",timeout=2)
        first=next(iter(parts["result"]),"").rsplit("/",1)[-1]
        segment=first if re.fullmatch(r"archive_\d{1,12}",first) else ""
    except HTTPError as e:
        if e.code!=404:return row
        segment=""
    except (OSError,RuntimeError):
        return row
    try:
        messages=[m for line in session_lines(c,uri,segment,0,8,timeout=2) if (m:=visible_message(line))]
        item=next((m for m in messages if m["role"]=="user"),next(iter(messages),None))
        if item:row["title"]=session_caption(item["text"])
    except (OSError,RuntimeError):
        pass  # A title timeout must not hide an existing session.
    return row


def session_matches(c,role,query,*,offset,size):
    root=shelves(role)["sessions"]
    # Native grep returns file and line addresses. Search both forms of JSON
    # string encoding, then require a match in visible message text.
    serialized={json.dumps(query,ensure_ascii=encode_unicode)[1:-1]
                for encode_unicode in (False,True)}
    pattern="|".join(re.escape(q) for q in sorted(serialized))
    try:
        result=c("search/grep",dict(uri=root,pattern=pattern,case_insensitive=True,
                                    node_limit=256,level_limit=4,strict=True),timeout=8)
    except HTTPError as e:
        if e.code!=404:raise
        result={}
    address=re.compile(re.escape(root)+r"/([^/]+)(?:/history/(archive_\d{1,12}))?/messages\.jsonl")
    selected={}
    needle=query.casefold()
    for hit in result.get("matches",[]):
        path=hit.get("uri","")
        ref=address.fullmatch(path)
        line=hit.get("line")
        if (not ref or not path_ok(path,[root]) or type(line) is not int or
                not 1<=line<=2000000):
            continue
        uid=root+"/"+ref[1]
        if uid in selected:continue
        msg=visible_message(hit.get("content"))
        if not msg:continue
        text=msg["text"]
        # JSON encoding and metadata also contain searchable strings. Ignore
        # matches outside the same text shown by the session reader.
        if needle not in text.casefold():continue
        start=max(0,text.casefold().find(needle)-22)
        selected[uid]=dict(uri=uid,title=("…" if start else "")+session_caption(text[start:]),
                           time=msg["time"],kind="session",role=role,author=role,folder=False,
                           segment=ref[2] or "",page=(line-1)//20+1,matchLine=line)
    items=list(selected.values())
    items.sort(key=lambda r:(str(r["time"] or ""),r["uri"]),reverse=True)
    return dict(items=items[offset:offset+size],more=len(items)>offset+size,offset=offset,
                partial=bool(result.get("limit_reached") or len(result.get("matches",[]))>=256))


def search_sessions(db,query,size=8):
    """Search the signed-in owner's saved Codex sessions."""
    term=query.strip()
    ensure(0<len(term)<=600 and 1<=size<=100,"api.invalid")
    bookmarks(db)
    result=session_matches(Client("archive"),"archive",term,offset=0,size=size)
    pin_rows(db,result["items"])
    return result


def listing(db,c,role,data):
    size,offset=page_args(data)
    view=data.get("shelf","all")
    if view=="stars":
        rows=[]
        term=data.get("query","").strip()
        ensure(len(term)<=600,"api.invalid")
        where=" WHERE instr(lower(coalesce(label,uri)),lower(?))>0" if term else ""
        args=(term,) if term else ()
        total=db.execute("SELECT count(*) FROM library_stars"+where,args).fetchone()[0]
        sql="SELECT role,uri,label,category,author FROM library_stars"+where+" ORDER BY ts DESC,uri,role LIMIT ? OFFSET ?"
        for s,u,label,category,author in db.execute(sql,(*args,size,offset)):
            if allowed(s,u):
                row=record({"uri":u},s)
                rows.append(dict(row,starred=True,title=label or row["title"],kind=category or row["kind"],
                                 author=author or row["author"]))
        return dict(items=rows,total=total,more=offset+size<total)
    roots=shelves(role)
    root=roots.get(view)
    ensure(root,"api.invalid")
    folder=data.get("folder") or root
    ensure(folder==root or (view!="all" and path_ok(folder,[root])),"api.invalid")
    kind=data.get("kind","")
    ensure(not kind or kind in KINDS,"api.invalid")
    resource=view in ("all","library","notes")
    author=data.get("author","")
    ensure(not author or (resource and author in ("owner",*AGENTS)),"api.invalid")
    tags=[ORIGIN] if resource else None
    if resource and kind:tags.append("kind="+kind)
    if author:tags.append("by="+author)
    info={}
    query=data.get("query","").strip()
    sort=data.get("sort","newest")
    if query and view=="sessions":
        ensure(len(query)<=600 and folder==root,"api.invalid")
        hit_page=session_matches(c,role,query,offset=offset,size=size)
        pin_rows(db,hit_page["items"])
        return hit_page
    if query:
        ensure(len(query)<=600,"api.invalid")
        opts=dict(query=query,target_uri=folder if view!="all" else list(ROOTS),limit=min(500,offset+size+1))
        if tags:opts["tags"]=tags
        if view=="skills" and root==folder:
            opts["limit"]=min(100,opts["limit"])
            hits=c("skills/find",opts)["skills"]
            # Native search can match a package's auxiliary files. Open the
            # registered skill, as the same shelf does when browsing folders.
            found={"skills":[dict(hit,uri=uri) for hit in hits
                            if skill_path(root,uri:=hit.get("skill_md_uri"))]}
        elif resource and role=="owner" and autolearn.snapshot(db).get("documentSearch")=="literal":
            opts["limit"]=offset+size+1
            hits=literal_documents(c,opts,offset)
            rows=[record(r,role) for r in hits[:size]]
            pin_rows(db,rows)
            return dict(items=rows,more=len(hits)>size,offset=offset)
        elif resource or view=="notebook":found={"resources":document_search(c,opts,offset=offset,info=info)}
        else:found=c("search/find",opts)
        results=[r for k in ("resources","memories","skills") for r in found.get(k,[])
                 if r.get("access")!="denied" and allowed(role,r.get("uri"))
                 and path_ok(r.get("uri"),ROOTS if view=="all" else [folder])
                 and not r.get("uri","").endswith("/.abstract.md")]
        if not resource and len(results)>=opts["limit"] and opts["limit"] in (100,500):
            info["partial"]=True
        rows=[record(r,role) for r in results[offset:offset+size]]
        more=len(results)>offset+size
    else:
        try:
            page=c.ls(folder,offset=offset,limit=size,recursive="true" if resource else "false",tags=tags,
                      sort_by="name" if sort=="name" else "mtime",sort_order="desc" if sort=="newest" else "asc")
        except HTTPError as e:
            if e.code==404 and not data.get("folder"):return dict(items=[],more=False,offset=offset)
            raise
        rows=[record(r,role) for r in page["result"] if r.get("access")!="denied" and allowed(role,r["uri"])
              and path_ok(r["uri"],ROOTS if view=="all" else [folder])]
        if view=="skills" and folder==root:
            for r in rows:
                if r["folder"]:
                    r.update(uri=r["uri"]+"/SKILL.md",folder=False)
        if role=="archive" and view=="sessions" and rows:
            unnamed=[r for r in rows if r["kind"]=="session" and r["title"]==title(r["uri"])]
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda r:session_preview(c,r),unnamed))
        more=page["has_more"]
    pin_rows(db,rows)
    return dict(items=rows,more=more,offset=offset,**info)

def session_page(c,role,uri,d):
    root="viking://user/"+role+"/sessions/"
    ensure(uri.startswith(root) and "/" not in uri[len(root):],"api.object_denied")
    # Read visible text only, directly from the native live tail or requested archive.
    # Tool payloads, instruction metadata and private reasoning never reach the browser.
    segment=d.get("segment","")
    ensure(not segment or re.fullmatch(r"archive_\d{1,12}",segment),"api.invalid")
    size,offset=page_args(d)
    try:
        parts=[]
        while True:
            page=c.raw("fs/ls",uri=uri+"/history",simple="true",limit=500,offset=len(parts),
                       sort_by="name",sort_order="asc")
            parts.extend(page["result"])
            if not page.get("has_more") or not page["result"]:break
    except HTTPError as e:
        if e.code!=404:raise
        parts=[]
    choices=sorted((k.rsplit("/",1)[-1] for k in parts if re.search(r"/archive_\d+$",k)),
                   key=lambda s:int(s.split("_")[1]),reverse=True)
    rows=session_lines(c,uri,segment,offset,size+1)
    if not rows and not segment and choices and not offset:
        segment=choices[0]
        rows=session_lines(c,uri,segment,offset,size+1)
    result=[]
    for index,line in enumerate(rows[:size],offset+1):
        if msg:=visible_message(line):
            result.append(dict(msg,line=index))
    label=next((m["text"] for m in result if m["role"]=="user"),result[0]["text"] if result else "")
    return dict(uri=uri,role=role,kind="session",title=session_caption(label),segments=choices,segment=segment,
                messages=result,more=len(rows)>size,page=offset//size+1)


def skill_path(root,uri):
    return path_ok(uri,[root]) and uri.removeprefix(root+"/").count("/")==1 and uri.endswith("/SKILL.md")

def skill_info(c,root,uri):
    from urllib.parse import quote
    ensure(skill_path(root,uri),"api.object_denied")
    slug=quote(uri.split("/")[-2],safe="")
    return c("skills/"+slug,target_uri=root,include_content="true",include_integrity="true")

def register(c,data,enabled):
    ensure(enabled,"api.knowledge_model")
    raw=data.get("text","").strip()
    ensure(raw.startswith("---\n") and len(raw.encode())<180000,"api.skill_invalid")
    check=c("skills/validate",dict(data=raw,strict=True,target_uri=SKILLS))
    ensure(check.get("valid"),"api.skill_invalid")
    slug=check.get("name","")
    ensure(re.fullmatch("[a-z0-9][a-z0-9-]{0,63}",slug),"api.skill_invalid")
    try:c("skills/"+slug,target_uri=SKILLS)
    except HTTPError as e:
        if e.code!=404:raise
    else:raise studio.Issue("api.object_conflict")
    result=c("skills",dict(data=raw,target_uri=SKILLS,wait=True),timeout=100)
    ensure(result["uri"]==SKILLS+"/"+slug,"api.object_conflict")
    return dict(uri=result["uri"]+"/SKILL.md")

def lineage(c,role,uri,d):
    shelves(role)
    base="viking://user/"+role+"/memories"
    ensure(path_ok(uri,[base+"/experiences"]) and uri.endswith(".md"),"api.object_denied")
    size,offset=page_args(d)
    a="agent-evolution/experiences/"
    track=c(a+"trajectories",experience_uri=uri,offset=offset,limit=size)
    counts=c(a+"outcomes",experience_uri=uri)["outcome_distribution"]
    items=[dict(uri=i["uri"],title=i.get("name") or title(i["uri"]),time=i.get("updated_at"))
           for i in track["items"] if i.get("access")!="denied" and path_ok(i.get("uri"),[base+"/trajectories"])]
    return dict(counts=counts,items=items,more=track["has_more"],page=offset//size+1)

def detail(db,client,role,uri):
    root=shelves(role).get("skills")
    if root and path_ok(uri,[root]) and uri.endswith("/SKILL.md"):
        skill=skill_info(client,root,uri)
        row=record(dict(uri=uri,modTime=skill.get("updated_at")),role)
        pin_rows(db,[row])
        return dict(row,content=skill["content"],registered=True,managed=False,editable=False,shared=root==SKILLS)
    data=client.raw("content/read",uri=uri,with_meta="true",raw="true")
    meta=client("fs/attrs",uri=uri).get("attrs") or {}
    stat=client("fs/stat",uri=uri)
    row=record(dict(stat,tags=meta.get("tags",[])),role)
    managed=path_ok(uri,ROOTS) and role=="owner" and ORIGIN in meta.get("tags",[])
    shared=False
    if managed:
        if uri.startswith(LIBRARY+"/edition-"):
            import plans
            row["issue"]=plans.publication(db,document=uri)
        access=client("acl",uri=uri)
        shared=any(a["principal"]=="user:*" for a in access["effective_entries"])
        # Bind the confirmation to the bytes shown, even on timestamp reuse.
        snapshot=[document_epoch(document_key(uri))[0],uri,data.get("meta",{}).get("timestamp_version"),data["result"],
                  sorted(meta.get("tags",[])),access["acl_mode"],
                  sorted(access["effective_entries"],key=lambda a:a["principal"])]
        row["documentTag"]=hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()
    pin_rows(db,[row])
    if role=="owner" and path_ok(uri,[COMPILED+"/briefing"]) and uri.endswith(".md"):
        import delivery
        dest=delivery.address(db)
        if dest:
            row["channel"]=dest.partition(":")[0]
            row["deliveryTag"]=delivery.code(json.dumps([uri,dest,data["result"]]))
            row["delivery"]=""
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='forwards'").fetchone():
                uid=delivery.code("briefing-"+row["deliveryTag"])
                sent=db.execute("SELECT state FROM forwards WHERE id=? AND route=?",(uid,dest)).fetchone()
                if sent:row["delivery"]=sent[0]
    version=data.get("meta",{}).get("timestamp_version")
    # JSON numbers beyond JS safe integers must round-trip exactly.
    if type(version) is int and version>2**53-1:version=str(version)
    return dict(row,content=data["result"],version=version,
                managed=managed,shared=shared,editable=managed and path_ok(uri,[LIBRARY]))

def revisions(client,role,uri,data):
    ensure(role=="owner" and path_ok(uri,[LIBRARY]) and uri.endswith(".md"),"api.object_denied")
    # Only show revisions for this exact, currently readable workspace article.
    attrs=client("fs/attrs",uri=uri).get("attrs") or {}
    ensure(ORIGIN in attrs.get("tags",[]),"api.object_denied")
    before=data.get("before","")
    ensure(not before or re.fullmatch(r"[a-f0-9]{40,64}",before),"api.invalid")
    result=client("snapshot/versions",uri=uri,limit=10,before_snapshot=before or None)
    versions=[dict(id=v["oid"],time=v["committer"]["time_seconds"]*1000)
              for v in result["versions"]]
    oid=data.get("revision")
    if not oid:return dict(items=versions,more=result.get("next_before_snapshot"))
    ensure(any(i["id"]==oid for i in versions),"api.object_denied")
    if data.get("diff")=="1":
        head=client("snapshot/versions",uri=uri,limit=1)["versions"][0]["oid"]
        diff=client("snapshot/diff",**{"path":uri,"from":oid,"to":head,"raw":"true"})
        return dict(diff=diff.get("diff_text") or "")
    return dict(content=client.snapshot(uri,oid))

class DocumentBusy(Exception):
    """Native batch could not acquire its path lock."""

def create_document(client,uri,body,tags,*,report_busy=False):
    # Only the native batch path checks absence under the destination lock.
    # Never fall back to an unconditional write, even after a lost response.
    from viking import SERVICE
    op=dict(uri=uri,content=body,mode="create",if_absent=True,tags=tags,acl=PRIVATE)
    try:
        result=client("content/batch-write",dict(root_uri=LIBRARY,operations=[op],
                      wait=True,use_snapshot=True,processing_mode="vectors_only"),timeout=75)
    except HTTPError as exc:
        if exc.code!=409 or exc.geturl()!=SERVICE+"/api/v1/content/batch-write":raise
        try:
            raw=exc.read(8193)
            payload=json.loads(raw) if len(raw)<=8192 else {}
            error=payload.get("error",{})
            conflict=payload.get("status")=="error" and error.get("code")=="CONFLICT"
        except (ValueError,AttributeError):
            conflict=False
        if conflict:
            if error.get("message")=="Target already exists: "+uri:
                raise studio.Issue("api.knowledge_exists") from None
            details=error.get("details")
            if (report_busy and isinstance(details,dict) and details.get("conflict_type")=="path_busy"
                    and details.get("retryable") is True
                    and all(details.get(field,LIBRARY)==LIBRARY for field in ("resource","uri"))):
                raise DocumentBusy() from None
        raise
    ensure(isinstance(result,dict) and result.get("root_uri")==LIBRARY and
           result.get("created")==[uri] and result.get("updated")==[] and
           result.get("unchanged")==[] and not result.get("conflicts") and
           not result.get("failed") and result.get("vector_status")=="complete","api.operation_failed")

def saved_detail(db,client,role,uri):
    # Called only after the native write has been acknowledged. Do not make
    # the user resubmit a change or trigger learning again to refresh a view.
    try:return detail(db,client,role,uri)
    except (OSError,IncompleteRead,RuntimeError,ValueError,KeyError,TypeError,AttributeError,studio.Issue):
        return dict(uri=uri,role=role,readPending=True)

def handle(db,action,d):
    uri=d.get("uri","")
    if action=="save" and not uri:
        # Keep local edits and ACL changes serialized through readback.
        target=document_key(LIBRARY+"/"+clean_title(d.get("title",""))+".md")
        with document_lock(target):
            return _handle(db,action,d,target)
    if uri and action in ("read","save","share") and path_ok(uri,ROOTS):
        with document_lock(uri):
            return _handle(db,action,d)
    return _handle(db,action,d)

def _handle(db,action,d,new_uri=None):
    if action=="settings":return settings(db)
    if action=="document-search":
        mode=d.get("mode")
        ensure(mode in ("combined","literal"),"api.invalid")
        if not db.in_transaction:db.execute("BEGIN IMMEDIATE")
        cfg=studio.config(db)
        cfg["documentSearch"]=mode
        studio.save(db,cfg)
        return dict(documentSearch=studio.config(db)["documentSearch"])
    if action=="automatic":return autolearn.toggle(db,d)
    if action=="recent-learning":return autolearn.recent(db)
    if action=="learned-experience":return autolearn.experience(db,d)
    if action=="learning-source":return autolearn.source_page(db,d.get("session",""))
    if action in ("archive","capture","import","sync-device"):
        import archive
        if action=="archive":return dict(archive.state(),device=archive.device_status(db))
        if action=="sync-device":
            enable=d.get("enable")=="1"
            ensure(not enable or settings(db)["model"],"api.knowledge_model")
            return archive.authorize(db,enable,d.get("device",""))
        if action=="capture":
            ensure(d.get("enable") in ("1","0"),"api.invalid")
            ensure(d["enable"]=="0" or settings(db)["model"],"api.knowledge_model")
            return archive.switch(d["enable"]=="1")
        ensure(settings(db)["model"],"api.knowledge_model")
        items=json.loads(d.get("items","null"))
        generation=archive.active_generation()
        ensure(generation,"api.archive_inactive")
        ensure(items is None or d.get("generation")==generation,"api.archive_changed")
        try:
            result=archive.accept(d.get("id",""),int(d.get("offset","0")),items,generation=generation)
        except studio.Issue as exc:
            if exc.args==("api.archive_inactive",) and archive.active_generation():
                raise studio.Issue("api.archive_changed") from None
            raise
        return dict(result,generation=generation) if items is None else result
    if action=="configure":return configure(db,d)
    ensure(read("knowledge-ready.json"),"api.knowledge_missing")
    bookmarks(db)
    role=d.get("role","owner")
    shelves(role)
    c=Client(role)
    uri=d.get("uri","")
    if action=="list":return listing(db,c,role,d)
    if action in ("graph","jobs","compile"):
        import synthesis
        ensure(role=="owner","api.object_denied")
        if action=="graph":return synthesis.graph(c,d)
        if action=="jobs":return synthesis.status(c,capabilities=True)
        return synthesis.submit(c,d,settings(db)["model"])
    if action=="register":
        ensure(role=="owner","api.object_denied")
        return register(c,d,settings(db)["model"])
    if action=="save":
        ensure(role=="owner" and d.get("kind") in KINDS,"api.invalid")
        body=d.get("text","")
        ensure(0<len(body.strip()) and len(body.encode())<=245000,"api.knowledge_body")
        stamp=autolearn.ticket(autolearn.snapshot(db))
        tags=[ORIGIN,"kind="+d["kind"],"by=owner"]
        if not uri:
            create_document(c,new_uri,body,tags+["title="+d["title"].strip()])
            autolearn.defer(db,stamp,role,"document",d["title"],d["title"],body)
            return saved_detail(db,c,role,new_uri)
        ensure(path_ok(uri,[LIBRARY]),"api.object_denied")
        old=detail(db,c,role,uri)
        check_document(old,d)
        ensure(old["editable"] and str(old["version"]).isdigit() and
               str(old["version"])==str(d.get("version")),"api.object_conflict")
        # Change only content. Never replay a previously observed grant.
        result=c.write(uri,body,acl=None,tags=tags+["title="+old["title"]],version=int(old["version"]))
        ensure(isinstance(result,dict) and result.get("uri")==uri,"api.operation_failed")
        db.execute("UPDATE library_stars SET category=?,author='owner' WHERE role=? AND uri=?",(d["kind"],role,uri))
        autolearn.defer(db,stamp,role,"document",old["title"],old["title"],body)
        return saved_detail(db,c,role,uri)
    ensure(allowed(role,uri),"api.object_denied")
    if action in ("report-status","report-run"):
        import synthesis
        submit=action=="report-run"
        return synthesis.session_report(c,uri,submit,d.get("request",""),submit and settings(db)["model"])
    if action=="revisions":return revisions(c,role,uri,d)
    if action=="lineage":return lineage(c,role,uri,d)
    if action=="audit":
        from urllib.parse import quote
        root=shelves(role)["skills"]
        skill_info(c,root,uri)
        audit=c("skills/"+quote(uri.split("/")[-2],safe="")+"/audit",target_uri=root,limit=60)
        return dict(items=[dict(user=x.get("actor_user_id"),action=x["operation"],time=x["occurred_at"])
                           for x in audit.get("events",[])])
    if action=="forward-briefing":
        import delivery,archive
        ensure(role=="owner" and path_ok(uri,[COMPILED+"/briefing"]) and uri.endswith(".md"),"api.object_denied")
        item=detail(db,c,role,uri)
        ensure(item.get("deliveryTag") and hmac.compare_digest(item["deliveryTag"],d.get("tag","")),"api.object_conflict")
        ensure(not archive.SENSITIVE.search(item["content"]),"api.archive_secret")
        target=delivery.address(db)
        ensure(target and delivery.code(json.dumps([uri,target,item["content"]]))==item["deliveryTag"],"api.connection_changed")
        uid=delivery.enqueue(db,"briefing-"+item["deliveryTag"],target,item["content"])
        ensure(uid,"api.choose_channel")
        row=db.execute("SELECT state FROM forwards WHERE id=?",(uid,)).fetchone()
        return dict(status=row[0])
    if action=="read":
        if "/sessions/" in uri and role!="owner":return session_page(c,role,uri,d)
        return detail(db,c,role,uri)
    if action=="share":
        ensure(role=="owner" and path_ok(uri,ROOTS) and d.get("value") in ("0","1"),"api.object_denied")
        old=detail(db,c,role,uri)
        ensure(old["managed"],"api.object_denied")
        shared=d["value"]=="1"
        if shared:
            check_document(old,d)
            ensure(not old["shared"],"api.object_conflict")
        mark_shared(c,uri,shared)
        item=saved_detail(db,c,role,uri)
        if item.get("readPending"):item["shared"]=shared
        return item
    if action=="star":
        ensure("/sessions/" not in uri,"api.invalid")
        if d.get("value")=="1":
            # Retain the bookmark label so even an opaque edition URI can be
            # found without requesting the contents of every saved article.
            item=c("fs/stat",uri=uri)
            ensure(not item.get("isDir"),"api.object_denied")
            if path_ok(uri,ROOTS) or role in AGENTS:
                item["tags"]=(c("fs/attrs",uri=uri).get("attrs") or {}).get("tags",[])
            meta=record(item,role)
            db.execute("""INSERT INTO library_stars(role,uri,ts,label,category,author) VALUES(?,?,?,?,?,?)
                ON CONFLICT(role,uri) DO UPDATE SET label=excluded.label,category=excluded.category,author=excluded.author""",
                (role,uri,time.time_ns(),meta["title"],meta["kind"],meta["author"]))
        else:
            db.execute("DELETE FROM library_stars WHERE role=? AND uri=?",(role,uri))
        return dict(ok=True)
    raise studio.Issue("api.invalid")
