"""Native gateway -> native OpenViking ACL and OpenBao permissions. Disposable Docker only."""
import hashlib, json, os, secrets, sys, time
from urllib.error import HTTPError

sys.path[:0]=["/app","/app/ops"]
import app, cabinet, cloud, knowledge, locker, studio, viking

def verify_share_replay(reply,first,*,revoked=False):
    # Paperclip may replay the first successful MCP receipt. It says nothing
    # about the current ACL. Reject extra data, even with a valid digest.
    if not revoked and reply==dict(uri=first["uri"],status="already_exists"):return
    text=json.dumps(first,ensure_ascii=False)
    expected=dict(content=text,data=dict(content=[dict(text=text,type="text")],isError=False,
                  spawnedLocalProcess=False,structuredContent=None,transport="mcp_http"))
    summary=reply["summary"].encode()
    assert reply==dict(sha256=hashlib.sha256(summary).hexdigest(),sizeBytes=len(summary),
                       redactedFields=[],summary=reply["summary"])
    assert json.loads(summary)==expected

def denied_by_backend(action):
    try:action()
    except HTTPError as exc:
        assert exc.code in (403,404),exc.code
        return
    raise AssertionError("withdrawn source still available")

def extended(call,batch,skill):
    # Only the internal fixture service sees these synthetic source messages.
    c=viking.Client("dot")
    sid="cv-people-"+batch
    peer="fixture.blue"+batch
    policy=dict(peer=dict(enabled=True),working_memory=dict(enabled=False),
                memory_types=["entities","preferences"])
    c("sessions",dict(session_id=sid,memory_policy=policy))
    path="sessions/"+sid
    c(path+"/messages/batch",dict(messages=[
        dict(role="user",content="CV-PEOPLE-"+batch+" Qing checks printed samples."),
        dict(role="user",peer_id=peer,content="I use indigo ink "+batch+".")]))
    rec=c(path+"/commit",dict(enable_working_memory=False))
    for _ in range(90):
        result=c("tasks/"+rec["task_id"])
        if result["status"] in ("completed","failed"):break
        time.sleep(1)
    assert result["status"]=="completed"
    for root in ("memories/entities","peers/"+peer+"/memories/preferences"):
        rows=c.ls("viking://user/dot/"+root,recursive="true",limit=1000)["result"]
        found=[r["uri"] for r in rows if not r.get("isDir") and batch in r["uri"] and r["uri"].endswith(".md")]
        assert len(found)==1,root
        assert batch in call("dot","learning-read",uri=found[0])["content"]
        call("codex","learning-read",True,uri=found[0])
    print("PASS synthetic person and contact extraction, cross-user denied")
    draft=dict(kind="skill",title="Print "+batch,
               text="Index printed receipts. Private marker omitted.",evidence="Trial A "+batch)
    first=call("hermes","knowledge-share",**draft)
    sample=viking.INBOX+"/hermes/Print_"+batch+".md"
    assert first==dict(uri=sample,shared=True)
    verify_share_replay(call("hermes","knowledge-share",**draft),first)
    def publish():return knowledge.collaborate("hermes","knowledge_share",draft)
    owner=viking.Client()
    original=owner.read(sample)
    assert publish()==dict(uri=sample,status="already_exists")
    collision=dict(draft,title="Print_"+batch)
    call("hermes","knowledge-share",True,**collision)
    call("hermes","knowledge-share",True,**dict(collision,text="Never replace the original."))
    print("PASS space title, exact replay, underscore collision denied")
    guide=call("dot","knowledge-read",uri=sample)
    assert guide["author"]=="hermes" and draft["text"] in guide["content"]
    assert guide["content"]==original
    assert owner.read(sample)==original
    args=dict(uri=sample,sha256=guide["sha256"],reference="lab-guide-"+batch,task="Compare fixture B")
    tracked=call("dot","experience-apply",**args)
    assert "content" not in tracked
    prior=c("sessions/"+tracked["session"]+"/context")["messages"]
    assert guide["content"] not in json.dumps(prior,ensure_ascii=False)
    report=dict(source=sample,sha256=guide["sha256"],kind="counterexample",title="Digital "+batch,
                text="Electronic receipts do not show ink.",evidence="Trial B "+batch)
    reply=call("dot","knowledge-share",**report)["uri"]
    counter=call("grok","knowledge-read",uri=reply)
    assert counter["author"]=="dot" and guide["sha256"] in counter["content"] and sample in counter["content"]
    assert guide["content"] not in counter["content"]
    assert knowledge.shared_source(viking.Client("codex"),sample)["content"]==guide["content"]
    registered=call("codex","knowledge-read",uri=skill)
    call("codex","experience-apply",uri=skill,sha256=registered["sha256"],
         reference="lab-skill-"+batch,task="Read registered sample")
    with app.connect() as db:
        assert not knowledge.handle(db,"share",dict(uri=sample,value="0"))["shared"]
    replay=call("hermes","knowledge-share",allow_denial=True,**draft)
    if replay is not None:verify_share_replay(replay,first,revoked=True)
    denied_by_backend(publish)
    call("hermes","knowledge-share",True,**dict(collision,text="Denied after withdrawal"))
    for role in viking.AGENTS:
        denied_by_backend(lambda:viking.Client(role).read(sample))
        call(role,"knowledge-read",True,uri=sample)
    assert owner.read(sample)==original
    assert owner("acl",uri=sample)["effective_entries"]==viking.PRIVATE["entries"]
    outcome=dict(reference=args["reference"],task=args["task"],result="No printed ink.")
    call("dot","task-outcome",True,**outcome)
    with app.connect() as db:
        denied_by_backend(lambda:knowledge.learning(db,"dot","task_outcome",outcome))
    assert c("sessions/"+tracked["session"]+"/context")["messages"]==prior
    call("dot","knowledge-share",True,**dict(report,title="After revoke "+batch))
    assert c("sessions/"+tracked["session"])["commit_count"]==0
    assert call("codex","knowledge-read",uri=reply)["content"]==counter["content"]
    print("PASS shared guide, registered skill, independent evidence, revoked before commit")

def fixture_gateway():
    if (not __debug__ or os.getenv("COGNIVA_TEAM_LAB")!="1" or app.ORIGIN or
        cloud.ORIGIN!="https://audit.invalid" or os.getenv("TEST_MODEL")!="http://lab:8111/v1"):
        raise SystemExit("Disposable team_lab.yml instance required")
    def rpc(role,method,**params):
        g=locker.vault("gateway-"+role)
        msg=studio.http("http://paperclip:3100"+g["path"],
             {"jsonrpc":"2.0","id":secrets.token_hex(12),"method":method,"params":params},
             headers={"Authorization":"Bearer "+g["token"],"Accept":"application/json, text/event-stream"},timeout=80)
        return msg.get("result") or {"isError":True}
    names={}
    for r in viking.AGENTS:
        items=rpc(r,"tools/list")["tools"]
        names[r]={i["name"].split(":")[-1]:i["name"] for i in items}
        assert {"knowledge-share","knowledge-find","knowledge-read","model-access","model-consult"}<=names[r].keys()
    def call(role,action,denied=False,*,allow_denial=False,**values):
        result=rpc(role,"tools/call",name=names[role][action],arguments=values)
        if allow_denial and result.get("isError"):return None
        if denied and action=="knowledge-read":
            assert not result.get("isError"),(role,action)
            assert json.loads(result["content"][0]["text"])==dict(
                ok=False,code="knowledge_unavailable",retryable=False,
                message="No shared content was returned. Do not retry or infer whether the item exists. Do not cite it.")
            return
        if denied:
            assert result.get("isError"),(role,action)
            return
        assert not result.get("isError"),(role,action)
        return json.loads(result["content"][0]["text"])
    return call

def run():
    call=fixture_gateway()
    batch=secrets.token_hex(4)
    with app.connect() as db:
        cfg=studio.config(db)
        assert knowledge.settings(db)["model"] and cfg["knowledge"]["url"]==os.environ["TEST_MODEL"]
        old=cfg.get("learning")
        cfg["learning"]=list(viking.AGENTS)
        studio.save(db,cfg)
    try:
        ref="fiction-"+batch
        results=[]
        name="sample-"+batch
        raw=f"---\nname: {name}\ndescription: Compare color swatches on a printed receipt.\n---\n\nCompare only the printed color code."
        skill=knowledge.register(viking.Client(),dict(text=raw),True)["uri"]
        for role in viking.AGENTS:
            c=viking.Client(role)
            task="LAB-COLOR-"+role+"-"+batch+" Check a sample swatch."
            assert call(role,"knowledge-read",uri=skill)["content"]==raw
            base="viking://user/"+role+"/memories/experiences/"
            uri=base+"sample-"+batch+".md"
            prior="For swatches "+batch+" compare the color with the printed receipt."
            c("content/write",dict(uri=uri,content=prior,mode="create",processing_mode="vectors_only",wait=True))
            found=call(role,"learning-find",query="swatches "+batch)
            assert found["enabled"] and any(i["uri"]==uri for i in found["items"]),(role,found)
            assert call(role,"learning-read",uri=uri)["content"]==prior
            other="dot" if role!="dot" else "codex"
            call(other,"learning-read",True,uri=uri)
            call(other,"experience-apply",True,uri=uri,reference=ref,task=task)
            row=call(role,"experience-apply",uri=uri,reference=ref,task=task)
            assert row["content"]==prior
            s="sessions/cv-task-"+hashlib.sha256((role+"\n"+ref).encode()).hexdigest()[:40]
            ms=c(s+"/context")["messages"]
            assert ms[-1]["parts"][0]["tool_input"]["uri"]==uri
            print(role,"actual read",len(ms),"parts OK, cross-identity access denied")
            args=dict(task=task,reference=ref,result="Counterexample: an electronic receipt has no printed color field.")
            rec=call(role,"task-outcome",**args)
            assert rec["status"]=="accepted"
            again=call(role,"task-outcome",**args)
            if "summary" in again:assert rec["task"] in again["summary"]
            else:assert again.get("status")=="already_submitted"
            # A different request with the same task ID must also deduplicate.
            changed=call(role,"task-outcome",**dict(args,result="Replayed after reconnect."))
            assert changed.get("status")=="already_submitted"
            assert c(s)["commit_count"]==1
            results.append((role,c,rec,uri))
        if sys.argv[1:]==["--extended"]:extended(call,batch,skill)
        print("native commits",len(results))
        for role,c,rec,uri in results:
            for _ in range(90):
                state=c("tasks/"+rec["task"])
                if state["status"] in ("completed","failed"):break
                time.sleep(1)
            assert state["status"]=="completed" and state["result"]["agent_evolution_enabled"]
            for _ in range(15):
                with app.connect() as db:
                    report=knowledge.handle(db,"lineage",dict(role=role,uri=uri))
                if report["items"]:break
                time.sleep(1)
            assert len(report["items"])==1 and dict(outcome="partial",count=1) in report["counts"]
            print(role,"native outcome recorded once, shared skill read")
    finally:
        with app.connect() as db:
            cfg=studio.config(db)
            if old is None:cfg.pop("learning",None)
            else:cfg["learning"]=old
            studio.save(db,cfg)
    if not old:
        for role in viking.AGENTS:assert not call(role,"learning-find",query="swatches")["enabled"]

if __name__=="__main__":run()
