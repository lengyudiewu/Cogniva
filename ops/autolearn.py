"""Event-only workspace learning. No transcript scan or second scheduler."""
import json
import re
import time
import secrets
from urllib.parse import urlsplit
import archive
import studio
from viking import AGENTS, PROFILES, path_ok

EXCLUDE=re.compile(
    r"(?:仅|只)(?:能|可|限)?(?:供|在|用于|用|作|做)?(?:这一次|这次|本次|一次|这轮|本轮|此次|当前(?:对话|会话|任务)|临时使用)|"
    r"(?:用完|用过|看完|结束后)(?:请|就|即|后|马上|立刻)*(?:忘|删除|丢弃)|"
    r"(?:不要|禁止|不能|不许|别|请勿|勿|不得|无需|不应)[^。！？\n]{0,18}?"
    r"(?:记住|学习|保存|留存|记下|记录|记忆|归档|提炼|入库|写入知识库|加入知识库)|"
    r"\b(?:do not|don['’]?t|never)\s+(?:add|put|write|commit|send|keep|include)\b"
    r"[^.!?\n]{0,50}\b(?:memory|memories|notes|knowledge base)\b|"
    r"\b(?:off the record|forget (?:this|it)|for this (?:turn|session|task) only)\b|"
    r"(?:不要|别|不许|禁止|不)(?:再)?(?:记住|记忆|学习|保存|留存|记录|归档)|"
    r"(?:this (?:time|once|session|task)|one[- ]time use) only|only (?:use )?(?:this time|once)|just this once|"
    r"(?:do not|don['’]?t|never) (?:remember|learn|store|save|retain|record)|"
    r"密码|口令|密钥|私钥|验证码|令牌|秘钥|助记词|(?:api|access|private)[ _-]?key\b|password|passwd|"
    r"(?:token|secret|authorization|cookie)\s*[\"']?\s*[:=]|bearer\s+|"
    r"-----BEGIN [^\n]*PRIVATE KEY|(?:(?<![a-zA-Z0-9])sk-|gh[pousr]_|github_pat_|xox[baprs]-)[\w-]{8,}",re.I)

def excluded(*parts):
    return any(not isinstance(s,str) or archive.SENSITIVE.search(s) or EXCLUDE.search(s) for s in parts)

def toggle(db,d):
    import knowledge
    studio.ensure(d.get("enable") in ("0","1"),"api.invalid")
    on=d["enable"]=="1"
    cfg=studio.config(db)
    if on:
        options=knowledge.settings(db)
        studio.ensure(options["ready"] and options["model"],"api.knowledge_model")
    # Do not restore a stale model or epoch after waiting on a remote grant.
    if not db.in_transaction:db.execute("BEGIN IMMEDIATE")
    current=studio.config(db)
    if on:studio.ensure(ticket(cfg)==ticket(current),"api.connection_changed")
    cfg=current
    # Retire the legacy profile writer when switching to filtered events.
    restart=cfg.get("active") and cfg.get("recall")
    previous=cfg.get("autoLearning")
    if not previous and on:cfg["learningSince"]=time.time()
    if not on:cfg.pop("learningSince",None)
    cfg.update(autoLearning=(previous or secrets.token_hex(16)) if on else "",
               recall=[],learning=list(AGENTS) if on else [])
    (studio.activate if restart else studio.save)(db,cfg)
    return dict(automatic=on)

def display(cfg):
    route=cfg.get("knowledge") or {}
    return dict(automatic=bool(cfg.get("autoLearning")),
                legacy=bool("autoLearning" not in cfg and (cfg.get("learning") or cfg.get("recall"))),
                extraction=dict(name=route.get("id",""),provider=route.get("provider") or
                                route.get("native") or urlsplit(route.get("url") or "").hostname or ""))

def snapshot(db):
    # Isolated library/desktop installs may not have a workspace yet.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='studio'").fetchone():return {}
    return studio.config(db)

def ticket(cfg):
    route=cfg.get("knowledge")
    if route and "cabinet" in route:
        route={k:route.get(k) for k in ("cabinet","url","id")}
    return cfg.get("autoLearning"),route

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS learning_receipts(
        session TEXT PRIMARY KEY, role TEXT, kind TEXT, source TEXT, task TEXT, state TEXT, at INTEGER)""")

def record(db,role,kind,source,reply):
    if not reply.get("session") or reply.get("status")=="already_submitted":return
    schema(db)
    db.execute("INSERT OR IGNORE INTO learning_receipts VALUES(?,?,?,?,?,?,?)",
               (reply["session"],role,kind,source[:96],reply.get("task"),reply["status"],time.time_ns()))
    db.execute("DELETE FROM learning_receipts WHERE session NOT IN (SELECT session FROM learning_receipts ORDER BY at DESC LIMIT 30)")

def submit(db,stamp,role,kind,source,question,answer):
    if not stamp[0] or not stamp[1] or excluded(source,question,answer):return
    import knowledge
    def current(**kw):
        cfg=studio.config(db)
        return ticket(cfg)==stamp and bool(knowledge.read("knowledge-ready.json")) and knowledge.route_active(db,cfg,stamp[1])
    sid="cv-auto-"+secrets.token_hex(16)
    try:
        if not current():return
        client=knowledge.Client(role)
        result=knowledge.task_record(client,sid,None,"task_outcome",
            dict(task=question,result=answer),current)
    except Exception:
        # A lost acknowledgement must not cause a second paid submission.
        result=dict(session=sid,status="unconfirmed")
    record(db,role,kind,source,result)

def recall(cfg,role,question,db=None):
    if not cfg.get("autoLearning") or not cfg.get("knowledge") or role not in PROFILES or excluded(question):return ""
    import knowledge
    stamp=ticket(cfg)
    def current():
        return db is None or ticket(studio.config(db))==stamp
    try:
        if not current():return ""
        root=knowledge.shelves(role)["memory"]+"/experiences"
        c=knowledge.Client(role)
        hits=c("search/find",dict(query=question[:600],target_uri=[root],level=2,limit=3),timeout=2)
        hints=[]
        for hit in hits.get("memories",[])[:3]:
            uri=hit.get("uri")
            if hit.get("access")=="denied" or not path_ok(uri,[root]) or not uri.endswith(".md"):continue
            if not current():return ""
            text=c("content/read",uri=uri,timeout=2)
            if not excluded(text):hints.append(text[:800])
        return "\n".join(hints) if current() else ""
    except Exception:
        return ""

def source_page(db,sid):
    import knowledge
    schema(db)
    row=db.execute("SELECT role FROM learning_receipts WHERE session=?",(sid,)).fetchone()
    studio.ensure(row and re.fullmatch("cv-(auto|task)-[a-f0-9]{32,64}",sid),"api.object_denied")
    role=row[0]
    uri="viking://user/"+role+"/sessions/"+sid
    return knowledge.session_page(knowledge.Client(role),role,uri,{})

def experience(db,d):
    import knowledge
    role,uri=d.get("role"),d.get("uri")
    schema(db)
    studio.ensure(role in ("owner",*AGENTS,*PROFILES) and
                  (role=="owner" or db.execute("SELECT 1 FROM learning_receipts WHERE role=?",(role,)).fetchone()) and
                  path_ok(uri,["viking://user/"+role+"/memories/experiences"]) and uri.endswith(".md"),
                  "api.object_denied")
    text=knowledge.Client(role).read(uri)
    studio.ensure(not excluded(text),"api.archive_secret")
    return dict(messages=[dict(text=text)])

def changed_experiences(client,role,sid,result):
    """Use the commit's own diff. Never correlate two independent mtime lists."""
    import knowledge
    base=f"viking://user/{role}/sessions/{sid}/history/"
    uri=result.get("memory_diff_uri")
    if not isinstance(uri,str) or not uri.startswith(base) or not re.fullmatch(
            r"archive_\d{1,12}/memory_diff\.json",uri[len(base):]):return None
    diff=json.loads(client("content/read",uri=uri,raw="true",timeout=2))
    if diff.get("archive_uri")!=uri.rsplit("/",1)[0]:return None
    ops=diff["operations"]
    root=f"viking://user/{role}/memories/experiences"
    rows=[]
    for change in ("adds","updates"):
        for item in ops[change]:
            target=item.get("uri")
            if (item.get("memory_type")!="experiences" or not path_ok(target,[root])
                    or not target.endswith(".md") or excluded(target)):continue
            rows.append(dict(uri=target,role=role,title=knowledge.title(target),change=change))
    return rows

def recent(db):
    import knowledge
    schema(db)
    rows=[]
    partial=False
    for sid,role,kind,source,task,state,at in db.execute(
            "SELECT * FROM learning_receipts ORDER BY at DESC LIMIT 6").fetchall():
        changes=None
        if task and state not in ("completed","failed"):
            try:
                client=knowledge.Client(role)
                receipt=client("tasks/"+task,timeout=2)
                status=receipt["status"]
                state=status if status in ("completed","failed","running","pending","queued","accepted") else "unconfirmed"
            except Exception:
                state="unconfirmed"
                partial=True
            if state=="completed":
                try:changes=changed_experiences(client,role,sid,receipt.get("result") or {})
                except (OSError,KeyError,TypeError,ValueError,RuntimeError,AttributeError):partial=True
        rows.append(dict(session=sid,role=role,kind=kind,source=source,state=state,
                         time=at//1000000,changes=changes))
    # Only display actual native experience titles. A completed commit may have no output.
    memories=[]
    for role in dict.fromkeys(r["role"] for r in rows):
        root="viking://user/"+role+"/memories/experiences"
        try:
            page=knowledge.Client(role).ls(root,limit=4,sort_by="mtime",sort_order="desc",timeout=2)
            for item in page["result"]:
                uri=item.get("uri")
                if item.get("access")=="denied" or not path_ok(uri,[root]) or not uri.endswith(".md"):continue
                name=knowledge.title(uri)
                if not excluded(name):memories.append(dict(role=role,title=name,uri=uri))
        except Exception:partial=True
    return dict(items=rows,memories=memories,partial=partial)
