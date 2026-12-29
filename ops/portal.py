"""Owner views. Tasks, activity and agent state come from Paperclip. Preferences stay in OpenViking."""
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
import json, re, secrets, time, uuid
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
import archive, cloud, desktop, knowledge, meter, studio, viking
from locker import read, vault
from studio import ensure

CARDS=("health","trend","team","usage","results","attention")
UNAVAILABLE=(OSError,HTTPException,KeyError,TypeError,ValueError,AttributeError,RuntimeError)
ACTIVE={"backlog","todo","in_progress","in_review","blocked"}
PERSONAS=(*viking.PROFILES,*viking.AGENTS,"archive","owner")
# Bound independent native reads across all browser tabs. Never pass SQLite
# handles into the pool or cache user credentials or profile text there.
READS=ThreadPoolExecutor(max_workers=4,thread_name_prefix="profile")

def prefs(db):
    return meter.preference(db,"home",dict(cards=list(CARDS),sizes={},counts={},seats=[],paused=False))

def update(db,data):
    payload=json.loads(data["value"])
    ensure(isinstance(payload,dict),"api.invalid")
    # Cards and seating share one row. Read it under the same write lock as the merge.
    if not db.in_transaction:db.execute("BEGIN IMMEDIATE")
    found=prefs(db)
    if data.get("scope")=="seats":
        seats=payload["seats"]
        ensure(isinstance(seats,list) and len(seats)<=1000 and
               all(isinstance(s,str) and re.fullmatch("[a-zA-Z0-9_-]{1,70}",s) for s in seats)
               and len(set(seats))==len(seats),"api.invalid")
        found.update(seats=seats,paused=payload.get("paused") is True)
    else:
        ensure(sorted(payload["cards"])==sorted(CARDS),"api.invalid")
        found.update(cards=payload["cards"],counts={},sizes={})
        for k in CARDS:
            count=int(payload.get("counts",{}).get(k,4))
            size=payload.get("sizes",{}).get(k,"auto")
            ensure(1<=count<=20 and size in ("auto","half","wide","large"),"api.invalid")
            if count!=4:found["counts"][k]=count
            if size!="auto":found["sizes"][k]=size
    meter.save(db,"home",found)
    return found

def identities(db):
    ids={a:kind.split(":")[0] for kind,a in db.execute("SELECT kind,agent FROM external_members")}
    h=read("team.json",{}).get("hermes")
    if h:ids[h]="hermes"
    try:
        c=vault("paperclip-codex")
        ids[c["agent"]]="codex"
        return ids,c
    except (OSError,KeyError,TypeError):return ids,None

def utc(ts):
    return dt.datetime.fromtimestamp(ts,dt.timezone.utc).isoformat().replace("+00:00","Z")

def decode(ts):
    if not ts:return 0
    try:return dt.datetime.fromisoformat(ts).timestamp()
    except (ValueError,TypeError):return 0

def issue(i):
    row=dict(id=i["id"],number=i.get("identifier") or "",title=i.get("title",""),status=i["status"],
                src=i.get("createdByAgentId"),agent=i.get("assigneeAgentId"),parent=i.get("parentId"),
                owner=bool(i.get("assigneeUserId")),finished=i.get("completedAt"),at=i.get("updatedAt") or i.get("createdAt"))
    marks=i.get("kvLabels")
    if isinstance(marks,dict) and marks.get(cloud.DIRECT_CHAT_LABEL)==cloud.DIRECT_CHAT_VALUE:
        row["privateChat"]=True
    return row

def work(c,**params):
    # The native index projection retains status, dates, creator, assignee
    # and parent without moving the task body on every refresh.
    params.setdefault("view","index")
    path="companies/"+c["company"]+"/issues?"+urlencode(params)
    items=desktop.pc(c,path)
    if isinstance(items,dict):items=items["issues"]
    return [issue(i) for i in items]

def pages(c,*,start=0,**params):
    # Use Paperclip's server-side filters. Bound the initial dashboard work;
    # older matching results remain available through the paged task view.
    rows=[]
    for offset in range(start,start+1000,100):
        part=work(c,limit=100,offset=offset,**params)
        rows.extend(part)
        if len(part)<100:return rows,False
    return rows,True

def task_rows(db,rows):
    """Private chats use native issues too. Match their origin, never their title."""
    rows=[r for r in rows if not r.get("privateChat")]
    if not rows:return []
    keys=[r["id"] for r in rows]
    slots="("+",".join("?" for _ in keys)+")"
    direct={r[0] for r in db.execute("SELECT issue FROM jobs WHERE coalesce(origin,'web')='web' AND issue IN "+slots,keys)}
    direct.update(r[0] for r in db.execute("SELECT receipt FROM member_requests WHERE scope='direct' AND receipt IN "+slots,keys))
    # A grouped or archived legacy conversation can predate request receipts.
    direct.update(r[0] for r in db.execute("SELECT issue FROM member_chat_layout WHERE issue IN "+slots,keys))
    # Legacy reply subscriptions were created exclusively by direct assistant chats.
    direct.update(r[0] for r in db.execute("SELECT issue FROM dot_delivery WHERE issue IN "+slots,keys))
    return [r for r in rows if r["id"] not in direct]

def task_page(db,c,size,offset=0,*,preview=False,**filters):
    """Apply Cogniva's origin rule before taking the requested page."""
    rows=[]
    remaining=offset
    native_offset=0
    needed=size if preview else size+1
    while len(rows)<needed:
        batch=work(c,limit=100,offset=native_offset,**filters)
        filtered=task_rows(db,batch)
        skip=min(remaining,len(filtered))
        remaining-=skip
        rows.extend(filtered[skip:])
        if len(batch)<100:break
        native_offset+=len(batch)
        if preview and native_offset>=1000 and len(rows)<size:
            return dict(items=rows,partial=True)
    return dict(items=rows[:size],more=len(rows)>size)

def recent_tasks(db,c,results):
    items={r["id"]:r for r in results}
    # Bound the scan just like pages(), even for a busy chat-only site.
    for offset in range(0,1000,100):
        batch=work(c,status="done",offset=offset,limit=100)
        items.update((r["id"],r) for r in task_rows(db,batch))
        if len(items)>=20 or len(batch)<100:break
    return sorted(items.values(),key=lambda r:r["at"] or "",reverse=True)[:20]

def project(rows,dates,zone):
    indexed={r["id"]:r for r in rows}
    daily={day:0 for day in dates}
    recent=[]
    roots={}
    for row in indexed.values():
        if row["status"]=="done":
            recent.append(row)
            ts=decode(row["finished"] or row["at"])
            if not ts or (day:=meter.date_of(ts,zone)) not in daily:continue
            daily[day]+=1
        elif row["status"] not in ACTIVE:continue
        current=row
        visited=set()
        while current.get("parent") in indexed and current["id"] not in visited:
            visited.add(current["id"])
            current=indexed[current["parent"]]
        root=current.get("parent") or current["id"]
        for actor in (row["src"],row["agent"]):
            if actor:roots.setdefault(root,set()).add(actor)
    current=[r for r in indexed.values() if r["status"] in ACTIVE]
    pending=owner_tasks(current)
    return dict(trend=list(daily.values()),results=sorted(recent,key=lambda r:r["at"] or "",reverse=True)[:20],
                running=len([r for r in current if r["status"]=="in_progress"]),
                open=len(current),joint=sum(len(v)>1 for v in roots.values()),attention=pending)

def owner_tasks(rows):
    return list({r["id"]:r for r in rows if r["owner"] and r["status"] in ACTIVE}.values())

def approvals(c):
    rows=desktop.pc(c,"companies/"+c["company"]+"/approvals?status=pending")
    return [dict(id=a["id"],type=a["type"],at=a["createdAt"]) for a in rows
            if a["status"]=="pending" and a.get("companyId",c["company"])==c["company"]]

def pending_sources(c,start=0):
    # Each source can succeed independently. Later windows contain only tasks.
    if not c:return [],[],["tasks","approvals"],False
    tasks=meter.BOARD.submit(pages,c,start=start,status=",".join(sorted(ACTIVE)))
    reviews=meter.BOARD.submit(approvals,c) if not start else None
    missing=[]
    try:rows,limited=tasks.result()
    except UNAVAILABLE:
        rows,limited=[],False
        missing.append("tasks")
    try:requests=reviews.result() if reviews else []
    except UNAVAILABLE:
        requests=[]
        missing.append("approvals")
    return rows,requests,missing,limited

def pending(db,c,d):
    size,offset=knowledge.page_args(d)
    start=int(d.get("cursor") or 0)
    ensure(0<=start<=10000000 and start%1000==0,"api.invalid")
    rows,reviews,missing,limited=pending_sources(c,start)
    items=[dict(a,kind="approval") for a in reviews]+[dict(r,kind="task") for r in owner_tasks(task_rows(db,rows))]
    more=len(items)>offset+size
    return dict(items=items[offset:offset+size],more=more,total=len(items),missing=missing,
                partial=limited or bool(missing),cursor=start+1000 if limited and not more else None)

def approval(c,uid):
    ensure(c,"api.paperclip_read")
    ident=str(uuid.UUID(uid))
    endpoint="approvals/"+ident
    row=desktop.pc(c,endpoint)
    ensure(row["companyId"]==c["company"] and row["id"]==ident,"api.invalid")
    try:
        linked=desktop.pc(c,endpoint+"/issues")
        tasks=[issue(i) for i in linked if i["companyId"]==c["company"]]
        missing=len(tasks)!=len(linked)
    except UNAVAILABLE:tasks,missing=[],True
    # Never forward adapter configuration, credentials or the raw payload.
    payload=row.get("payload")
    parts=[]
    if isinstance(payload,dict):
        for key in ("name","title","agentId","role","adapterType","capabilities","description","reason","strategy","summary"):
            value=payload.get(key)
            if key=="agentId" and (not isinstance(value,str) or not re.fullmatch("[0-9a-fA-F-]{36}",value)):continue
            if isinstance(value,str) and value.strip() and not archive.SENSITIVE.search(value):
                parts.append(value.strip())
    return dict(id=ident,kind=row["type"],status=row["status"],time=row.get("createdAt"),
                agent=row.get("requestedByAgentId"),updatedAt=row.get("updatedAt"),
                summary="\n".join(dict.fromkeys(parts)),items=tasks,itemsMissing=missing)

def desktop_phase(db,listing):
    device=desktop.device(db)
    if device and desktop.moved(device):return "reconnect"
    return listing[0]["status"] if listing else "new"

def roster(db,ids,agents,rows,issues_ok):
    cfg=studio.config(db)
    people={}
    for a,k in ids.items():
        if k=="hermes" and cfg.get("active"):
            try:live=studio.report(cfg)
            except UNAVAILABLE:live={}
            status=("idle" if live["online"] else "offline") if "online" in live else "unknown"
            people[a]=dict(id=a,role=k,name=(cfg.get("profile") or {}).get("name") or "Hermes",
                status=status,phase="degraded" if live.get("degraded") else status,
                description=(cfg.get("model") or {}).get("id") or "")
        elif k=="codex":
            listing=desktop.listing(db)
            if listing:people[a]=dict(id=a,role=k,name="Codex",status=listing[0]["status"],phase=desktop_phase(db,listing),description=listing[0]["task"])
        elif k in ("grok","dot"):
            try:
                bind=cloud.handle(db,"state",dict(provider=k,bot=a),include_roster=False)
                if bind.get("agent") and bind["agent"]!=a:raise ValueError()
                status=bind.get("phase")
                if status not in ("ready","expired","recovery","reconnect") and agents.get(a,{}).get("lifecycleState")!="ready":
                    continue
                if status!="ready" and not bind.get("binding"):continue
                current=("busy" if bind.get("busy") else "idle") if status=="ready" else "offline"
            except (*UNAVAILABLE,cloud.Problem):
                if agents.get(a,{}).get("lifecycleState")!="ready":continue
                bind={}
                current=status="unknown"
            if "name" in bind:
                name=bind["name"]
            else:
                row=db.execute("SELECT name FROM external_members WHERE agent=?",(a,)).fetchone()
                if not row:continue
                name=row[0]
            people[a]=dict(id=a,name=name,role=k,status=current,phase=status,description="")
    for ident,person in people.items():
        agent=agents.get(ident,{})
        tasks=[r for r in rows if r["agent"]==ident and r["status"] in ACTIVE]
        active=next((r for r in tasks if r["status"]=="in_progress"),None)
        if person["status"] not in ("offline","unknown"):
            if agent.get("status") in ("paused","error","terminated"):person["status"]="paused" if agent["status"]=="paused" else "offline"
            elif active or agent.get("status")=="running":person["status"]="busy"
            elif tasks and person["status"]=="idle":person["status"]="waiting"
        if active:person["description"]=active["title"]
        person.update(last=agent.get("lastHeartbeatAt"),pending=len(tasks) if issues_ok else None)
    return sorted(people.values(),key=lambda p:("hermes","codex","dot","grok").index(p["role"]))

def overview(db,zone,ids,c):
    presentation=prefs(db)
    dates=meter.days(zone,7)
    today,reviews,missing,limited=pending_sources(c)
    errors=["Paperclip"] if missing else []
    partial=limited
    today=task_rows(db,today)
    rows={r["id"]:r for r in today}
    agents={}
    totals={}
    if c:
        submit=meter.BOARD.submit
        members=submit(desktop.pc,c,"companies/"+c["company"]+"/agents")
        completed=submit(pages,c,status="done",updatedSince=utc(meter.bounds(dates[0],zone)[0]))
        latest=submit(work,c,limit=24)
        try:agents={a["id"]:a for a in members.result()}
        except UNAVAILABLE:errors.append("Paperclip")
        try:
            recent,truncated=completed.result()
            partial|=truncated
            recent=task_rows(db,recent)
            rows.update({r["id"]:r for r in recent})
            totals=project(rows.values(),dates,zone)
            if len(recent)<20:
                # Older results fill the card only. They do not affect work
                # in progress or this week's collaboration count.
                totals["results"]=recent_tasks(db,c,totals["results"])
        except UNAVAILABLE:errors.append("Paperclip")
        try:rows.update({r["id"]:r for r in task_rows(db,latest.result())})
        except UNAVAILABLE:errors.append("Paperclip")
    if "tasks" in missing:
        # The chart needs both activity and completion counts.
        for key in ("trend","joint","running","open"):totals.pop(key,None)
    attention=owner_tasks(today)
    totals.update(attention=attention,approvals=reviews,pendingMissing=missing,
                  pendingPartial=limited,pendingCount=len(attention)+len(reviews))
    names=labels(db,ids)
    for r in [*rows.values(),*attention,*totals.get("results",[])]:
        r["creator"]=names.get(r["src"]) or agents.get(r["src"],{}).get("name")
        r["assignee"]=names.get(r["agent"]) or agents.get(r["agent"],{}).get("name")
    people=roster(db,ids,agents,list(rows.values()),not limited and "tasks" not in missing)
    rank={key:i for i,key in enumerate(presentation["seats"])}
    people.sort(key=lambda p:rank.get(p["id"],len(rank)))
    return dict(people=people,days=dates,layout=presentation,metrics=totals,missing=sorted(set(errors)),partial=partial,
                activityLimited=partial or len(rows)>50,
                activity=sorted(rows.values(),key=lambda r:r["at"] or "",reverse=True)[:50])

def labels(db,ids):
    result={a:name for a,name in db.execute("SELECT agent,name FROM external_members")}
    for a,k in ids.items():
        if k=="hermes":result[a]=(studio.config(db).get("profile") or {}).get("name") or "Hermes"
        if k=="codex":result[a]="Codex"
    return result

def activity(db,c,d):
    """Page native tasks, excluding private requests typed in the chat UI.

    Paperclip has status and participant filters, but no source=assignee
    filter. Scan only as far as needed to fill this page, within a bounded
    window. A cursor lets the reader advance beyond a sparse window.
    """
    size,offset=knowledge.page_args(d)
    scope=d.get("scope","all")
    status=d.get("status","")
    start=int(d.get("cursor") or 0)
    ensure(scope in {"all","team","self","scheduled"} and (not status or status in ACTIVE|{"done","cancelled"})
           and 0<=start<=10000000,"api.invalid")
    filters={"status":status} if status else {}
    if d.get("agent"):filters["participantAgentId"]=str(uuid.UUID(d["agent"]))
    rows=[]
    following=None
    has_schedule=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='occurrences'").fetchone()
    for cursor in range(start,start+1000,100):
        batch=work(c,limit=100,offset=cursor,**filters)
        if not batch:break
        keys=[r["id"] for r in batch]
        slots="("+",".join("?" for _ in batch)+")"
        scheduled={r[0] for r in db.execute("SELECT issue FROM occurrences WHERE issue IN "+slots,keys)} if has_schedule else set()
        for r in task_rows(db,batch):
            if not r["src"]:continue
            joint=bool(r["agent"] and r["src"]!=r["agent"])
            kind="team" if joint else "self"
            timed=r["id"] in scheduled
            if scope not in ("all",kind) and not (scope=="scheduled" and timed):continue
            rows.append(dict(r,scheduled=timed))
        if len(batch)<100 or len(rows)>offset+size:break
    else:following=start+1000
    more=len(rows)>offset+size
    page=rows[offset:offset+size]
    if page:
        names={a["id"]:a["name"] for a in desktop.pc(c,"companies/"+c["company"]+"/agents")}
        for r in page:
            r["source"]=names.get(r["src"],"Agent")
            r["target"]=names.get(r["agent"],"Agent") if r["agent"] and r["agent"]!=r["src"] else None
    return dict(items=page,more=more,cursor=following)

def details(c,d,*,relations=False):
    ensure(c,"api.paperclip_read")
    uid=str(uuid.UUID(d["id"]))
    path="issues/"+uid
    item=desktop.pc(c,path)
    ensure(item["companyId"]==c["company"] and item["id"]==uid,"api.invalid")
    replies=desktop.pc(c,path+"/comments?order=desc&limit=50")
    messages=[]
    after=item.get("createdAt")
    assignee=item.get("assigneeAgentId")
    for m in replies:
        if m.get("deletedAt") or not m.get("body"):continue
        author=m.get("authorAgentId")
        at=m.get("createdAt")
        if (m.get("authorUserId") or author and author==item.get("createdByAgentId") and author!=assignee):
            if decode(at)>decode(after):after=at
        messages.append(dict(body=m["body"],at=at,agent=author))
    # A progress comment does not rule out a later native final summary.
    latest=next((m for m in messages if m["agent"]==assignee),None)
    try:result=cloud.run_reply(lambda p:desktop.pc(c,p),item,after)
    except HTTPError as exc:
        if exc.code not in (403,404):raise
        result=None
    if result and (not latest or decode(result.get("at"))>decode(latest["at"])):
        if latest and latest["body"]==result["body"]:messages.remove(latest)
        messages.insert(0,result)
    task=dict(**issue(item),body=item.get("description") or "",messages=messages,latestRequest=after)
    if not relations:return task
    parent=next((issue(p) for p in (item.get("ancestors") or []) if p.get("id")==item.get("parentId")),None)
    try:
        links=work(c,parentId=item["id"],limit=11)
        children=[r for r in links if r["parent"]==item["id"]]
    except (OSError,KeyError,ValueError):children=None
    return dict(task,ancestor=parent,
                children=children[:10] if children is not None else None,more=bool(children and len(children)>10))

def find(db,c,d,ids=None):
    query=d.get("q","").strip()
    ensure(0<len(query)<=150,"api.invalid")
    result=dict(missing=[],tasks=[],chats=[],knowledge=[],credentials=[],sessions=[],people=[])
    # Search enrolled names and platform aliases without waking any device,
    # reading a channel conversation or changing a runner binding.
    profiles=ids if ids is not None else identities(db)[0]
    aliases={"dot":"Dots ChatGPT","grok":"Grok Bot","codex":"Codex","hermes":"Hermes"}
    matches={a:(k,n) for a,n in labels(db,profiles).items() if (k:=profiles.get(a)) in aliases
             and query.casefold() in (n+" "+aliases[k]).casefold()}
    cloud_ids=set()
    if c and any(k in ("dot","grok") for k,n in matches.values()):
        try:
            cloud_ids={p["id"] for p in desktop.pc(c,"companies/"+c["company"]+"/agents")
                       if p.get("lifecycleState")=="ready"}
        except UNAVAILABLE:result["missing"].append("Paperclip")
    for a,(k,name) in matches.items():
        if k in ("dot","grok") and a not in cloud_ids:continue
        if k=="hermes" and not studio.config(db).get("active"):continue
        if k=="codex" and not desktop.device(db):continue
        result["people"].append(dict(id=a,name=name,platform=aliases[k].split()[0]))
    term="%"+query.replace("!","!!").replace("%","!%").replace("_","!_")+"%"
    db.execute("CREATE TABLE IF NOT EXISTS chat_options(chat TEXT PRIMARY KEY, persona TEXT NOT NULL, choice TEXT NOT NULL)")
    result["chats"]=[dict(r) for r in db.execute("""SELECT id,title,coalesce(persona,'personal') AS persona
                 FROM chats LEFT JOIN chat_options ON chats.id=chat_options.chat
                 WHERE archived=0 AND (title LIKE ? ESCAPE '!' OR EXISTS
                 (SELECT 1 FROM turns WHERE turns.chat=chats.id AND
                 (question LIKE ? ESCAPE '!' OR answer LIKE ? ESCAPE '!')))
                 ORDER BY updated DESC LIMIT 8""",(term,term,term))]
    person=desktop.device(db)
    if person:
        result["sessions"]=[dict(id=r["id"],name=r.get("name"),root=r.get("root"))
            for r in desktop.public(person)["threads"] if query.casefold() in str(r.get("name","")).casefold()][:8]
    try:
        if c:
            found=task_page(db,c,8,preview=True,q=query)
            result["tasks"]=found["items"]
            if found.get("partial"):result["missing"].append("Paperclip")
        else:result["missing"].append("Paperclip")
    except UNAVAILABLE:result["missing"].append("Paperclip")
    try:
        knowledge.bookmarks(db)
        client=viking.Client("owner")
        # Only the signed-in owner's search uses the private experience shelf.
        # Older deployments may not expose that shelf yet.
        shelves=knowledge.shelves("owner")
        for shelf in (("all","memory") if "memory" in shelves else ("all",)):
            try:
                if shelf=="memory" and studio.config(db).get("documentSearch")=="literal":
                    opts=dict(target_uri=shelves[shelf],query=query,limit=10,tags=[])
                    hits=knowledge.literal_documents(client,opts,0)
                    page=dict(items=[knowledge.record(r,"owner") for r in hits])
                else:page=knowledge.listing(db,client,"owner",dict(shelf=shelf,query=query,size="10"))
                result["knowledge"].extend(page["items"])
                if page.get("partial"):result["missing"].append("OpenViking")
            except (studio.Issue,*UNAVAILABLE):result["missing"].append("OpenViking")
    except UNAVAILABLE:result["missing"].append("OpenViking")
    try:
        saved=knowledge.search_sessions(db,query)
        result["archives"]=saved["items"]
        if saved.get("partial"):result["missing"].append("OpenViking")
    except UNAVAILABLE:result["missing"].append("OpenViking")
    result["missing"]=sorted(set(result["missing"]))
    import cabinet
    cabinet.index(db)
    result["credentials"]=cabinet.listing(db,dict(query=query,size="10"))["items"]
    return result

def observe(role,args):
    # Independent preferences go into the reporting identity's private memory.
    # Only the signed-in owner can see different members together or post corrections.
    topic=args["topic"].strip()
    text=args["text"].strip()
    evidence=args.get("evidence","").strip()
    attitude="correction" if role=="owner" else args.get("view","observation")
    ensure((role in viking.AGENTS and attitude in ("observation","different")) or
           (role=="owner" and attitude=="correction"),"api.invalid")
    ensure(0<len(topic)<=100 and "\n" not in topic and "\r" not in topic and 0<len(text)<=2000 and
           len(evidence)<=800 and (evidence or role=="owner") and not archive.SENSITIVE.search(
               "\n".join([topic,text,evidence])),"api.invalid")
    seed=str(time.time_ns())+"-"+secrets.token_hex(5)
    uri=f"viking://user/{role}/memories/preferences/{role}/{attitude}-{seed}.md"
    content="# "+topic+"\n\n"+text+("\n\n> "+evidence.replace("\n","\n> ") if evidence else "")
    saved=viking.Client(role)("content/write",dict(uri=uri,mode="create",content=content,
        processing_mode="vectors_only",wait=True),timeout=70)
    ensure(saved.get("uri")==uri,"api.operation_failed")
    return dict(uri=uri)

def memories(data):
    page=int(data.get("page","1"))
    ensure(1<=page<=10000,"api.invalid")
    role=data.get("role","")
    ensure(not role or role in PERSONAS,"api.invalid")
    # The source index holds the only copy. Merge the newest preference pages by time.
    limit=16
    cursor=data.get("cursors","")
    pos=json.loads(cursor) if cursor else {}
    ensure(isinstance(pos,dict),"api.invalid")
    items=[]
    more=False
    skipped=[]
    clients={}
    roles=(role,) if role else PERSONAS
    ensure(all(0<=int(pos.get(k,0))<=200000 for k in roles),"api.invalid")
    def listing(k):
        user=f"viking://user/{k}/memories/preferences"
        try:
            c=viking.Client(k)
            rows=c.ls(user,recursive="true",offset=int(pos.get(k,0)),limit=limit+1,sort_by="mtime",sort_order="desc")["result"]
            return k,c,[r for r in rows if viking.path_ok(r.get("uri"),[user])]
        except HTTPError as e:return k,None,[] if e.code==404 else None
        except (OSError,RuntimeError):return k,None,None
    for k,client,rows in READS.map(listing,roles):
        if rows is None:
            skipped.append(k)
            continue
        clients[k]=client
        items.extend((k,r) for r in rows)
        more|=len(rows)>limit
    def when(pair):
        row=pair[1]
        ordered=re.search(r"-(\d{18,20})-[a-f0-9]{10}\.md$",row["uri"])
        return decode(row.get("modTime")),int(ordered[1]) if ordered else 0
    items.sort(key=when,reverse=True)
    selected=[]
    for k,r in items:
        if len(selected)>=limit:
            more=True
            break
        pos[k]=int(pos.get(k,0))+1
        if not r.get("isDir"):selected.append((k,r,READS.submit(clients[k].read,r["uri"])))
    result=[]
    for k,r,future in selected:
        uri=r["uri"]
        try:body=future.result()
        except (OSError,RuntimeError):
            skipped.append(k)
            continue
        if not isinstance(body,str) or not body.strip():continue
        subject=knowledge.title(uri)
        kind="preference"
        evidence=""
        m=re.fullmatch(r"(correction|observation|different)-\d+-[a-f0-9]{10}\.md",uri.split("/")[-1])
        if m and body.startswith("# "):
            kind=m[1] if m[1]!="correction" or k=="owner" else "preference"
            subject,_,body=body[2:].partition("\n\n")
            body,_,evidence=body.partition("\n\n> ")
        result.append(dict(topic=subject[:100],body=body[:2000],evidence=evidence.replace("\n> ","\n")[:800],
                           time=r["modTime"],role=k,uri=uri,kind=kind))
    return dict(items=result,more=more and bool(items),cursors=json.dumps(pos),missing=sorted(set(skipped)))

def handle(db,action,d):
    zone=db.execute("SELECT zone FROM owner").fetchone()[0] or "UTC"
    if action=="layout":return update(db,d)
    if action=="prices":return meter.change_prices(db,d)
    if action=="perspectives":return memories(d)
    if action=="correct":return observe("owner",d)
    ids,c=identities(db)
    if action=="home":return overview(db,zone,ids,c)
    if action=="task":
        import plans
        task=details(c,d,relations=True)
        names=labels(db,ids)
        for r in [task,task["ancestor"],*(task["children"] or [])]:
            if r:r.update(creator=names.get(r["src"]),assignee=names.get(r["agent"]))
        for m in task["messages"]:m["name"]=names.get(m["agent"])
        return dict(task,document=plans.publication(db,issue=task["id"]))
    if action=="children":
        ensure(c,"api.paperclip_read")
        uid=str(uuid.UUID(d["id"]))
        size,offset=knowledge.page_args(d)
        items=work(c,parentId=uid,limit=size+1,offset=offset)
        ensure(all(r["parent"]==uid for r in items),"api.invalid")
        names=labels(db,ids)
        for r in items:r.update(creator=names.get(r["src"]),assignee=names.get(r["agent"]))
        return dict(items=items[:size],more=len(items)>size)
    if action=="activity":
        ensure(c,"api.paperclip_read")
        page=activity(db,c,d)
        names=labels(db,ids)
        for r in page["items"]:
            r.update(creator=names.get(r["src"]) or r["source"],assignee=names.get(r["agent"]) or r["target"])
        return dict(page,people=[dict(id=k,name=v) for k,v in names.items()])
    if action=="search":return find(db,c,d,ids)
    if action=="usage":
        count=int(d.get("days","7"))
        ensure(count in (1,7,30),"api.invalid")
        return dict(meter.report(db,zone,count,ids,c),names=labels(db,ids) if ids else {})
    if action=="pending":return pending(db,c,d)
    if action=="approval":return approval(c,d["id"])
    if action=="tasks":
        ensure(c,"api.paperclip_read")
        size,offset=knowledge.page_args(d)
        filters={}
        if d.get("agent"):filters["assigneeAgentId"]=str(uuid.UUID(d["agent"]))
        if d.get("status"):
            ensure(d["status"] in ACTIVE|{"done","cancelled"},"api.invalid")
            filters["status"]=d["status"]
        if d.get("q"):filters["q"]=d["q"].strip()[:150]
        if d.get("day"):
            day=d["day"]
            ensure(day in meter.days(zone,8) and filters.get("status")=="done","api.invalid")
            # A completed task may receive later comments. updatedBefore would drop it.
            rows,partial=pages(c,updatedSince=utc(meter.bounds(day,zone)[0]),**filters)
            rows=[r for r in task_rows(db,rows) if meter.date_of(decode(r["finished"] or r["at"]),zone)==day]
            return dict(items=rows[offset:offset+size],more=len(rows)>offset+size,partial=partial,
                        total=None if partial else len(rows))
        return task_page(db,c,size,offset,**filters)
    raise studio.Issue("api.invalid")
