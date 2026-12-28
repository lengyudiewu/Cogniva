"""Present the operator's native OpenViking Compile configurations, receipts and outputs."""
import hashlib
import json
import re
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler

import studio
from studio import ensure
from viking import LIBRARY, INBOX, COMPILED, Direct, path_ok

EXAMPLES="viking://system/compile/example-skills/"
GRAPH_SKILL="viking://user/owner/skills/knowledge-graph"
JOBS={"briefing":EXAMPLES+"daily-report","wiki":EXAMPLES+"llm-wiki","graph":GRAPH_SKILL,"analysis":EXAMPLES+"knowledge-distillation"}
GRAPH_URL=("https://raw.githubusercontent.com/volcengine/OpenViking/v0.5.10/"
           "examples/compile/ov-compile-skills/knowledge-graph/SKILL.md")
GRAPH_SHA="484c020008322523b702932aa7840ff4a326d51c3c4073b168d98a558b87f972"
GRAPH_FORMAT=("The installed OpenViking content writer accepts .txt, not .jsonl. Write the exact "
              "line-delimited JSON required by the Skill to relations.txt instead of relations.jsonl. "
              "Use openviking_write. Keep entity files, provenance and semantics unchanged.")

def install_graph(client):
    try:
        client("fs/stat",uri=GRAPH_SKILL+"/SKILL.md")
        return
    except HTTPError as e:
        if e.code!=404:raise
    # Fetch only a pinned upstream example on explicit first use. Never send a library URI,
    # API key or any document to the download server. No script or executable is installed.
    try:
        with build_opener(ProxyHandler({}),Direct()).open(GRAPH_URL,timeout=16) as resp:
            data=resp.read(100000)
    except OSError:
        raise studio.Issue("api.skill_fetch") from None
    ensure(hashlib.sha256(data).hexdigest()==GRAPH_SHA,"api.skill_fetch")
    result=client("skills",dict(data=data.decode(),target_uri=GRAPH_SKILL.rsplit("/",1)[0],wait=True),timeout=90)
    ensure(result.get("uri")==GRAPH_SKILL,"api.skill_fetch")

def job_spec(kind):
    ensure(kind in JOBS,"api.invalid")
    spec={"compile_name":"cogniva-"+kind,"skill":JOBS[kind],"from":[LIBRARY,INBOX],"to":COMPILED+"/"+kind}
    if kind=="graph":spec["instruction"]=GRAPH_FORMAT
    return spec

def saved(client,kind):
    spec=job_spec(kind)
    rows=client("compile/configs",compile_name=spec["compile_name"])["configs"]
    current=next((r for r in rows if r["compile_name"]==spec["compile_name"]),None)
    if current:
        ensure(all(current.get(k)==v for k,v in spec.items()),"api.compile_drift")
    return current

def history(client,current):
    if current is None:return []
    runs=client("compile/runs",compile_name=current["compile_name"],limit=8)["runs"]
    def receipt(run):
        result=run.get("result") or {}
        status=run["status"]
        if result.get("completion_status")=="partial":status="partial"
        return dict(id=run["task_id"],status=status,time=run["created_at"],end=run.get("finished_at"),
                    mode=(run.get("meta") or {}).get("mode"),
                    counts={k:result[k] for k in ("created","updated","deleted") if k in result})
    return [receipt(run) for run in runs]

def schedules(client,*,skip_drift=False,drifted=None):
    """Expose only the workspace's managed schedules. OpenViking owns the clock."""
    configs=client("compile/configs",timeout=3)["configs"]
    items=[]
    for key in JOBS:
        spec=job_spec(key)
        current=next((r for r in configs if r.get("compile_name")==spec["compile_name"]),None)
        if not current or not current.get("update_schedule"):continue
        if not all(current.get(k)==v for k,v in spec.items()):
            ensure(skip_drift,"api.compile_drift")
            if drifted is not None:drifted.append(key)
            continue
        enabled=current.get("auto_update")
        last=current.get("last_run_time")
        items.append(dict(id="compile:"+key,state="scheduled" if enabled else "paused",name=key,
                    target=dict(kind="compile",source=key,frequency=current["update_schedule"].get("frequency")),
                    next=current.get("next_triggered_slot") if enabled else None,
                    last=round(last*1000) if isinstance(last,(int,float)) else None))
    return items

def status(client,*,capabilities=False):
    out={}
    for kind in JOBS:
        try:config=saved(client,kind)
        except studio.Issue as exc:
            if exc.args!=("api.compile_drift",):raise
            out[kind]=dict(runs=[],auto=False,next=None,drift=True)
            continue
        out[kind]=dict(runs=history(client,config),auto=bool(config and config.get("auto_update")),
                       next=config and config.get("next_triggered_slot"))
    result=dict(jobs=out,partial=any(v.get("drift") for v in out.values()))
    if capabilities:
        try:result["available"]=client("compile/capabilities").get("can_create",False)
        except (OSError,RuntimeError):
            result.update(available=False,partial=True)
    return result

def submit(client,d,enabled):
    kind=d.get("job")
    spec=job_spec(kind)
    auto=d.get("auto")
    ensure(auto in ("0","1",None),"api.invalid")
    ensure(enabled or auto=="0","api.knowledge_model")
    key=d.get("request","")
    if auto is None:ensure(re.fullmatch("[0-9a-f-]{32,36}",key),"api.invalid")
    current=saved(client,kind)
    schedule={"frequency":"daily"}
    if current is None:
        ensure(auto!="0","api.invalid")
        if kind=="graph":install_graph(client)
        args={"auto_update":True,"update_schedule":schedule} if auto=="1" else {}
        client("compile/create",dict(spec,args=args))
    elif auto is not None:
        client("compile/config/update",dict(spec,expected_revision=current["revision"],
               auto_update=auto=="1",update_schedule=current.get("update_schedule") or schedule))
    if auto is None:
        task=client("compile",dict(compile_name=spec["compile_name"]),submission="cogniva-"+key)
        return dict(id=task["task_id"],status=task["status"])
    return dict(auto=auto=="1")

def session_report(client,uri,submit=False,request="",enabled=False):
    """Use a single native session directory. No transcript copy or periodic trigger."""
    root="viking://user/"+client.user
    sessions=root+"/sessions"
    ensure(client.user!="owner" and path_ok(uri,[sessions]) and "/" not in uri[len(sessions)+1:],"api.object_denied")
    key="cogniva-session-"+hashlib.sha256(uri.encode()).hexdigest()[:20]
    target=root+"/resources/reports/"+key
    spec={"compile_name":key,"skill":EXAMPLES+"ov-session-report","from":[uri],"to":target}
    current=next((r for r in client("compile/configs",compile_name=key)["configs"] if r["compile_name"]==key),None)
    if current:
        ensure(all(current.get(k)==v for k,v in spec.items()) and not current.get("auto_update"),"api.compile_drift")
    runs=history(client,current)
    last=runs[0] if runs else {}
    status=last.get("status","notStarted")
    if submit:
        ensure(enabled,"api.knowledge_model")
        ensure(re.fullmatch("[0-9a-f-]{32,36}",request),"api.invalid")
        if status in ("pending","queued","running","cancelling"):return dict(status=status)
        if not current:
            ensure(client("fs/stat",uri=uri).get("isDir"),"api.object_denied")
            client("compile/create",dict(spec,args={}))
        task=client("compile",dict(compile_name=key),submission="cogniva-"+request)
        return dict(status=task["status"])
    content=""
    record=None
    if status not in ("pending","queued","running","cancelling"):
        try:
            rows=client.ls(target,recursive="true",sort_by="mtime",sort_order="desc",limit=100)["result"]
        except HTTPError as exc:
            if exc.code!=404:raise
            rows=[]
        record=next((r for r in rows if not r["isDir"] and r.get("access")!="denied" and path_ok(r["uri"],[target]) and r["uri"].endswith(".md")),None)
        if record:
            content=client.read(record["uri"])
    # Native output files do not carry a run ID. Never infer which run wrote them.
    return dict(status=status,content=content,time=last.get("time"),
                artifactTime=record and record.get("modTime"),artifactUri=record and record["uri"])


def edges(content):
    # Keep native statement directions and multiple relationship types, never infer edges
    # from co-occurrence or visual proximity.
    result=[]
    unreadable=0
    for line in content.splitlines():
        if not line.strip():continue
        try:
            obj=json.loads(line)
            if not isinstance(obj,dict):raise ValueError()
            fields=[obj.get(k) for k in ("from","to","relation")]
            if not all(isinstance(v,str) and v.strip() and len(v)<=200 for v in fields):raise ValueError()
            label=obj.get("label")
            proof=obj.get("evidence")
            refs=[u for u in proof if path_ok(u,[LIBRARY,INBOX])][:24] if isinstance(proof,list) else []
            result.append(dict(source=fields[0],target=fields[1],type=fields[2],
                         label=label[:120] if isinstance(label,str) and label else fields[2],refs=refs))
        except (TypeError,ValueError):
            unreadable+=1
    return dict(edges=result,unreadable=unreadable)

def graph(client,d):
    offset=int(d.get("offset","0"))
    ensure(0<=offset<500000,"api.invalid")
    for file in ("relations.txt","relations.jsonl"):
        try:
            result=client("content/read",uri=COMPILED+"/graph/"+file,raw="true",offset=offset,limit=301)
        except HTTPError as e:
            if e.code==404:continue
            raise
        lines=result.splitlines()
        return dict(edges("\n".join(lines[:300])),more=len(lines)>300,offset=offset+min(len(lines),300))
    return dict(edges=[],more=False,unreadable=0)
