"""Native gateway -> native OpenViking ACL and OpenBao permissions. Disposable Docker only."""
import json, os, secrets, sys, time
from urllib.error import HTTPError

sys.path[:0]=["/app","/app/ops"]
import app, cabinet, cloud, knowledge, locker, studio, viking

def run():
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
    def call(role,action,denied=False,**values):
        result=rpc(role,"tools/call",name=names[role][action],arguments=values)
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
    batch=secrets.token_hex(4)
    # Independent notebook entries survive changing clients. Opaque IDs are never authorizations.
    for role in viking.AGENTS:
        assert {"notebook-save","notebook-list","notebook-read"}<=names[role].keys()
    note=dict(kind="experience",title="重装演练 "+batch,text="比对归档编号，保留原始回执。"+batch)
    saved=call("codex","notebook-save",**note)
    replay=call("codex","notebook-save",**note)
    assert replay==saved or ("sha256" in replay and saved["id"] in replay["summary"])
    assert sum(r["id"]==saved["id"] for r in call("codex","notebook-list",page="1")["items"])==1
    assert call("codex","notebook-read",id=saved["id"])["text"]==note["text"]
    # Change both the device and task, keeping only the server-side Codex identity.
    import io,sqlite3,team
    with sqlite3.connect(":memory:") as paired:
        paired.row_factory=sqlite3.Row
        paired.executescript("""CREATE TABLE desktop(slot,fingerprint,team,roots,seen);
            CREATE TABLE jobs(id,device,kind,state);""")
        def read_from_device(task,expected):
            request=dict(jsonrpc="2.0",id=secrets.token_hex(8),method="tools/call",
                         params=dict(name=names["codex"]["notebook-read"],arguments=dict(id=saved["id"])))
            body=json.dumps(request).encode()
            env={"REQUEST_METHOD":"POST","CONTENT_LENGTH":str(len(body)),"wsgi.input":io.BytesIO(body),
                 "HTTP_AUTHORIZATION":"Bearer "+locker.team_key("job-"+task)}
            status=[]
            reply=b"".join(team.desktop_gateway(env,lambda s,h:status.append(s),lambda:paired))
            assert int(status[0][:3])==expected
            if expected==200:
                result=json.loads(reply)["result"]
                assert json.loads(result["content"][0]["text"])["text"]==note["text"]
        first=secrets.token_hex(16)
        second=secrets.token_hex(16)
        paired.execute("INSERT INTO desktop VALUES(1,'old','yes',?,?)",(json.dumps(["*"]),time.time()))
        paired.execute("INSERT INTO jobs VALUES(?,'old','send','working')",(first,))
        read_from_device(first,200)
        paired.execute("UPDATE desktop SET fingerprint='replacement'")
        paired.execute("INSERT INTO jobs VALUES(?,'replacement','send','working')",(second,))
        read_from_device(first,401)
        read_from_device(second,200)
    paired.close()
    uri="viking://user/codex/resources/notebook/"+saved["id"]+".md"
    for role in ("hermes","dot","grok"):
        call(role,"notebook-read",True,id=saved["id"])
        call(role,"knowledge-read",True,uri=uri)
    call("codex","notebook-read",True,id="../dot")
    call("codex","notebook-save",True,kind="memory",title="Sensitive",text="password="+batch)
    counter=call("dot","notebook-save",kind="counterexample",title="核对例外 "+batch,
                 text="旧客户端未上报编号时，先核对原文。"+batch)
    call("codex","notebook-read",True,id=counter["id"])
    with app.connect() as db:
        rec=knowledge.handle(db,"read",dict(role="codex",uri=uri))
        assert not rec["shared"] and rec["kind"]=="experience" and rec["title"]==note["title"]
        rows=knowledge.handle(db,"list",dict(role="codex",shelf="notebook"))
        assert any(row["uri"]==uri for row in rows["items"])
        knowledge.handle(db,"star",dict(role="codex",uri=uri,value="1"))
        favorites=knowledge.handle(db,"list",dict(role="owner",shelf="stars",query=note["title"]))
        assert favorites["items"][0]["kind"]=="experience" and favorites["items"][0]["uri"]==uri
        knowledge.handle(db,"star",dict(role="codex",uri=uri,value="0"))
        try:knowledge.handle(db,"read",dict(role="grok",uri=uri))
        except studio.Issue:pass
        else:raise AssertionError("notebook boundary")
    print("PASS role notebooks: gateway writes, replay, independent counterexample, private reads and owner view")
    with app.connect() as db:
        assert not studio.config(db).get("channels") and knowledge.settings(db)["ready"]
        def save(op,**kw):return knowledge.handle(db,op,kw)
        def vault(op,**kw):
            result=cabinet.handle(db,op,kw)
            db.commit()  # separate request before calling the gateway
            return result
        secret_text="Fixture "+batch
        doc=save("save",kind="knowledge",title="Private "+batch,text=secret_text)
        uri=doc["uri"]
        for role in viking.AGENTS:
            call(role,"knowledge-read",True,uri=uri)
        assert save("share",uri=uri,value="1",documentTag=doc["documentTag"])["shared"]
        for role in viking.AGENTS:
            assert call(role,"knowledge-read",uri=uri)["content"]==secret_text
        doc=save("share",uri=uri,value="0")
        assert not doc["shared"]
        for role in viking.AGENTS:
            call(role,"knowledge-read",True,uri=uri)
            assert all(row["uri"]!=uri for row in call(role,"knowledge-find",query=secret_text))
        print("PASS 4 native gateways: private denied, shared read, revoke, search excludes private")
        new=save("save",kind="knowledge",text="新版 "+batch,uri=uri,version=str(doc["version"]),documentTag=doc["documentTag"])
        assert new["version"]!=doc["version"] and not new["shared"]
        versions=save("revisions",uri=uri)["items"]
        assert len(versions)==2
        prior=versions[-1]["id"]
        assert save("revisions",uri=uri,revision=prior)["content"]==secret_text
        assert secret_text in save("revisions",uri=uri,revision=prior,diff="1")["diff"]
        for bad in (dict(revision="a"*40),dict(revision=prior,role="personal")):
            try:save("revisions",uri=uri,**bad)
            except studio.Issue:pass
            else:raise AssertionError("access to unrelated revision")
        print("PASS native snapshot versions, diff and per-document scope")
        # An unbroken, token-dense paragraph must not be silently dropped by
        # the 512-token local encoder. Download assertions check its vectors.
        long_body=("内部样本 x=9_+%*|~! " * 750)+"正文末尾 "+batch
        long_doc=save("save",kind="knowledge",title="整篇索引 "+batch,text=long_body)
        assert save("read",uri=long_doc["uri"])["content"]==long_body
        print("PASS original text survives native local indexing",len(long_body))
        evidence="靛蓝纸样优先核对色号 "+batch
        sent=call("dot","knowledge-share",kind="experience",title="纸样 "+batch,text=evidence)
        assert sent["shared"]
        for i in range(10):
            if any(r["uri"]==sent["uri"] for r in call("codex","knowledge-find",query=evidence)):break
            time.sleep(1)
        else:raise AssertionError("shared record missing in native search")
        assert call("codex","knowledge-read",uri=sent["uri"])["content"]==evidence
        save("share",uri=sent["uri"],value="0")
        for role in viking.AGENTS:
            call(role,"knowledge-read",True,uri=sent["uri"])
        print("PASS Dot shares, Codex finds and reads, owner withdraws, including from author")
        def count():return studio.http(os.environ["TEST_MODEL"]+"/count-model",headers={"X-Lab-Model":"cabinet"})["count"]
        before=count()
        rec=vault("save",kind="api",name="Lab "+batch,values=json.dumps(dict(auth="bearer",
                model="cabinet",endpoint=os.environ["TEST_MODEL"],secret="test-cabinet")))
        key=rec["id"]
        assert "test-cabinet" not in json.dumps(rec)
        assert vault("verify",id=key,version="1")["matched"]
        rec=vault("grant",id=key,version="1",codex="1")
        assert any(x["id"]==key for x in call("codex","model-access"))
        assert not any(x["id"]==key for x in call("grok","model-access"))
        call("grok","model-consult",True,model=key,question="Fixture")
        assert call("codex","model-consult",model=key,question="Fixture")["answer"]=="联调收到 73"
        vault("grant",id=key,version="2")
        # Repeated identical writes can replay an old receipt. They must not call the provider again.
        again=rpc("codex","tools/call",name=names["codex"]["model-consult"],
                  arguments=dict(model=key,question="Fixture"))
        assert again.get("isError") or "sha256" in json.loads(again["content"][0]["text"])
        call("codex","model-consult",True,model=key,question="Different fixture")
        assert count()==before+1
        print("PASS single upstream call; repeat replayed or denied, fresh request denied")
        assert not vault("restore",id=key,version="3",target="2")["grants"]
        vault("delete",id=key,version="4")
        assert vault("undelete",id=key,version="5")["version"]==5
        assert len(vault("history",id=key)["items"])==5
        runner=locker.call("auth/approle/login",locker.read("runner.json"))["auth"]["client_token"]
        try:locker.call("cabinet/data/items/"+key,token=runner)
        except HTTPError as exc:assert exc.code==403
        else:raise AssertionError("runner can read owner secrets")
        print("PASS OpenBao: approved model only, no secret return, revoke, restore, soft-delete, runner denied")

if __name__=="__main__":run()
