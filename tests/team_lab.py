"""Inside the disposable web container only, with tests/lab.py as the model."""
import os,sys,time,secrets,json,uuid
sys.path[:0]=["/app","/app/ops"]
import app, studio, desktop, cloud, locker
from urllib.error import HTTPError

def run():
    if (not __debug__ or os.getenv("COGNIVA_TEAM_LAB")!="1" or cloud.ORIGIN!="https://audit.invalid"
        or app.ORIGIN or os.getenv("TEST_MODEL")!="http://lab:8111/v1"):
        raise SystemExit("Disposable team_lab.yml instance required")
    prefix,call=cloud.management()
    with app.connect() as db:
        assert not studio.config(db).get("model") and not desktop.device(db)
        assert not db.execute("SELECT 1 FROM external_members").fetchone()
        locker.vault("fake","test-lab")
        studio.activate(db,{**studio.config(db),"active":True,
                        "model":dict(id="lab",provider="custom",url="http://lab:8111/v1",ref="fake"),
                        "profile":dict(name="Test",style="",call="")})
    for role in ("dot","grok"):
        with app.connect() as db:
            pair=cloud.handle(db,"invite",dict(provider=role,name="Demo "+role))
            assert pair["phase"]=="pairing" and pair["code"]
            opts=dict(provider=role,bot=pair["agent"],binding=pair["binding"])
            assert cloud.handle(db,"disconnect",opts)["ok"]
            try:
                cloud.handle(db,"invite",opts)
            except cloud.Problem as exc:
                assert str(exc)=="api.connection_changed"
            else:
                raise AssertionError("Disconnected binding accepted")
            current=cloud.handle(db,"state",dict(provider=role,bot=pair["agent"]))
            assert current["phase"]=="new" and not current.get("binding")
            fresh=dict(provider=role)
            if role=="grok":
                fresh.update(bot=pair["agent"],route="shared",add="",name="Grok Bot")
            renewed=cloud.handle(db,"invite",fresh)
            assert renewed["phase"]=="pairing" and renewed["code"]
            assert renewed["agent"]==pair["agent"] and renewed["binding"] and renewed["binding"]!=pair["binding"]
            print("PASS",role,"stale binding rejected; new invitation for same agent")
    profiles=call(prefix+"tools/profiles")["profiles"]
    ids=locker.read("team.json")["profiles"]
    assert set(ids)=={"dot","grok","hermes","codex"} and len(set(ids.values()))==4
    assert len(profiles)==4 and {p["id"] for p in profiles}==set(ids.values())
    for profile in profiles:
        # A pending Dot has no native installation. Reinviting must not restore a grant.
        expected=["gateway"] if profile["id"]==ids["dot"] else ["agent","gateway"]
        actual=sorted(b["targetType"] for b in profile["bindings"])
        assert actual==expected,(actual,expected)
    print("4 deny-by-default profiles, native Dot/Grok invite/disconnect/reinvite")
    for _ in range(100):
        if call("agents/"+locker.vault("paperclip-hermes")["agent"])["lifecycleState"]=="ready":break
        time.sleep(2)
    else:raise AssertionError("Hermes not ready")
    with app.connect() as db:
        assert studio.config(db)["model"]["url"]=="http://lab:8111/v1"
        assert not studio.config(db).get("channels") and not desktop.device(db)
    secret=secrets.token_hex(32)
    root="http://127.0.0.1:8080/api/desktop/"
    def poll(**fields):
        return studio.http(root+"poll",dict(team=True,machine="Lab",roots=["*"],**fields),
                  {"X-Device":secret,"X-Cogniva":"1"})
    def next_job():
        for _ in range(60):
            j=poll().get("job")
            if j:
                assert poll(accepted=j["id"])["busy"]==j["id"]
                return j
            time.sleep(.2)
        raise AssertionError("No job")
    def close(j):
        assert poll(accepted=j["id"],result=dict(id=j["id"],state="done",text="Codex mock 81",
                                      thread="fixture",turn="t"))["ack"]==j["id"]
    def rpc(role,method="tools/list",params=None):
        if role=="desktop":
            url=root+"tools"
            token=job["gateway"]
        else:
            g=locker.vault("gateway-"+role)
            url="http://paperclip:3100"+g["path"]
            token=g["token"]
        return studio.http(url,{"jsonrpc":"2.0","id":1,"method":method,"params":params or {}},
             headers={"Authorization":"Bearer "+token,"Accept":"application/json, text/event-stream"})
    def tool(role,n,**args):
        name=next(t["name"] for t in rpc(role)["result"]["tools"] if t["name"].endswith(":"+n))
        reply=rpc(role,"tools/call",dict(name=name,arguments=args))["result"]
        assert not reply.get("isError"),n
        return json.loads(reply["content"][0]["text"])
    paired=poll(join=True)
    with app.connect() as db:desktop.handle(db,"approve",dict(code=paired["code"]))
    poll()
    for role in ("codex","hermes","dot","grok"):
        rows=tool(role,"members")
        assert {x["name"] for x in rows}=={"Codex","Hermes"}
        if role in ("dot","grok"):
            assert not any(t["name"].endswith(":delegate") for t in rpc(role)["result"]["tools"])
    print("4 authenticated gateways, pending agents excluded")
    foreign=locker.vault("gateway-dot")["token"]
    other=locker.vault("gateway-grok")
    try:
        studio.http("http://paperclip:3100"+other["path"],{"jsonrpc":"2.0","id":1,"method":"tools/list"},
                    headers={"Authorization":"Bearer "+foreign,"Accept":"application/json, text/event-stream"})
    except HTTPError as exc:assert exc.code==401
    else:raise AssertionError("gateway identity mismatch accepted")
    with app.connect() as db:
        initial=desktop.handle(db,"send",dict(root=":recent",prompt="Local test "+uuid.uuid4().hex[:6]))
    job=next_job()
    assert not job["delegated"]
    assert rpc("desktop","initialize",dict(protocolVersion="2025-03-26",capabilities={},clientInfo=dict(name="fixture",version="1")))["result"]["serverInfo"]
    uid=tool("desktop","delegate",member=locker.vault("paperclip-hermes")["agent"],
             task="Check a fictional report "+uuid.uuid4().hex[:8])["issue"]
    prefix,call=cloud.management()
    for _ in range(80):
        if call("issues/"+uid)["status"]=="done":break
        time.sleep(.4)
    result=tool("desktop","result",issue=uid)
    assert result==dict(status="done",replies=["Lab result 73"]),result.get("status")
    close(job)
    try:rpc("desktop")
    except HTTPError as exc:assert exc.code==401
    else:raise AssertionError("turn credential survived")
    print("web -> desktop -> Hermes gateway -> model tool call -> done, single result, expired turn")
    poll()
    uid=tool("hermes","delegate",member=locker.vault("paperclip-codex")["agent"],
             task="Review a test "+uuid.uuid4().hex[:8])["issue"]
    j=next_job()
    assert j["delegated"] and j["root"]==":recent" and not j["thread"]
    job=j
    delegate=next(x["name"] for x in rpc("desktop")["result"]["tools"] if x["name"].endswith(":delegate"))
    nested=rpc("desktop","tools/call",dict(name=delegate,arguments=dict(parent="current",
               member=locker.vault("paperclip-hermes")["agent"],task="Check the appendix "+uuid.uuid4().hex[:8])))["result"]
    assert nested.get("isError")
    assert not call(prefix+"issues?parentId="+uid+"&view=index")
    close(j)
    assert tool("hermes","result",issue=uid)==dict(status="done",replies=["Codex mock 81"])
    print("PASS native cycle rejection, no second issue or retry")
    poll()
    h=locker.vault("paperclip-hermes")
    agent=locker.vault("paperclip-codex")["agent"]
    parent=desktop.assign(h,h["agent"],"Check a river bulletin. SUBTASK="+agent)
    uid=parent["id"]
    subjob=next_job()
    assert subjob["delegated"]
    close(subjob)
    with app.connect() as db:
        import portal
        children=portal.handle(db,"children",dict(id=uid))["items"]
        assert len(children)==1 and children[0]["agent"]==agent
        child=children[0]["id"]
        assert portal.handle(db,"task",dict(id=child))["ancestor"]["id"]==uid
        page=portal.handle(db,"activity",dict(scope="team",status="done",agent=agent))
        assert any(r["id"]==child for r in page["items"])
        assert not any(r["number"]==initial["number"] for r in page["items"])
    print("PASS native subtask, parent navigation and participant filter")
    with app.connect() as db:
        rows=cloud.activity(db)
        assert not any(x["number"]==initial["number"] for x in rows)
        assert {("Hermes","Codex"),("Codex","Hermes")} <= {(x["source"],x["target"]) for x in rows if x["status"]=="done"}
        assert not db.execute("SELECT 1 FROM jobs WHERE origin='team' AND (answer IS NOT NULL OR prompt!='')").fetchone()
        desktop.handle(db,"forget",{"code":paired["code"]})
    print("Hermes -> Codex -> done, native activity, no duplicate text")
    denied=next(x["name"] for x in rpc("hermes")["result"]["tools"] if x["name"].endswith(":finish"))
    try:attempt=rpc("grok","tools/call",dict(name=denied,arguments={}))
    except HTTPError as exc:assert exc.code in (400,401,403,404,422)
    else:assert "error" in attempt or attempt["result"].get("isError")
    g=locker.vault("gateway-dot")
    call("tool-gateway/gateway-tokens/"+g["tokenId"]+"/revoke",dict(companyId=prefix.split("/")[1]))
    try:rpc("dot")
    except HTTPError as exc:assert exc.code==401
    else:raise AssertionError("revoked gateway credential survived")
    assert rpc("grok")["result"]["tools"]
    print("cross-role calls denied, revoked grant rejected, other role unaffected")
if __name__=="__main__":run()
