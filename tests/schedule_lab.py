"""Fresh disposable team_lab.yml only. Pass its unique initial password on stdin.
Covers real HTTP, native Hermes profiles, Paperclip, OVPack and a simulated iLink peer.
Do not run on an initialized workspace.
"""
import datetime as dt
import hashlib
from http.client import HTTPConnection
import io
import json
import os
import secrets
import sys
import time
import uuid
import zipfile
from zoneinfo import ZoneInfo

sys.path[:0]=["/app","/app/ops"]
import app,cloud,delivery,locker,plans,studio,viking

def until(f,limit=140):
    end=time.monotonic()+limit
    while time.monotonic()<end:
        value=f()
        if value:return value
        time.sleep(1)
    raise AssertionError("Timed out at "+str(f.__code__.co_firstlineno))

def run():
    if (not __debug__ or os.getenv("COGNIVA_TEAM_LAB")!="1" or app.ORIGIN or
        cloud.ORIGIN!="https://audit.invalid" or os.getenv("TEST_MODEL")!="http://lab:8111/v1" or
        studio.wxroot!="http://lab:8111"):
        raise SystemExit("Disposable isolated team lab required")
    with app.connect() as db:
        assert not studio.config(db).get("model") and not studio.config(db).get("channels")
        assert not db.execute("SELECT started FROM owner").fetchone()[0]
    pwd=secrets.token_urlsafe(28)
    cookie=""
    def send(path,expected=200,**fields):
        nonlocal cookie
        client=HTTPConnection("127.0.0.1",8080,timeout=160)
        client.request("POST","/api/"+path,json.dumps(fields),
            {"Content-Type":"application/json","X-Cogniva":"1","Cookie":cookie})
        response=client.getresponse()
        data=response.read()
        client.close()
        if response.status!=expected:
            code=json.loads(data).get("code") if response.getheader("Content-Type","").startswith("application/json") else None
            raise AssertionError((path,response.status,code))
        if response.getheader("Set-Cookie"):cookie=response.getheader("Set-Cookie").split(";")[0]
        if response.getheader("Content-Type")=="application/zip":return data
        return json.loads(data)
    def fake(route):
        return studio.http("http://lab:8111/"+route)
    send("plans/backup",401,scopes="settings",request=str(uuid.uuid4()))
    send("login",username="admin",password=sys.stdin.readline().strip())
    send("plans/list",403)
    send("password",new=pwd,confirm=pwd)
    send("zone",zone="Asia/Shanghai")
    assert not send("plans/list")["ready"]
    before=fake("v1/count-model")
    def backup():
        args={"request":str(uuid.uuid4()),"scopes":",".join(plans.SCOPES)}
        item=send("plans/backup",**args)["id"]
        assert item==send("plans/backup",**args)["id"]
        return item
    def wait_for(**fields):
        def done():
            rows=[r for r in send("plans/receipts",size="50")["items"]
                  if all(r.get(k)==v for k,v in fields.items())]
            if not rows:return
            assert len(rows)==1
            record=rows[0]
            if record["state"] not in ("working","queued","assigned"):
                assert record["state"]=="done",record["detail"]
                return record
        return until(done,200)
    def download(record):
        data=send("plans/download",id=record["id"],password=pwd)
        assert hashlib.sha256(data).hexdigest()==record["checksum"]
        with zipfile.ZipFile(io.BytesIO(data)) as bundle:
            assert bundle.testzip() is None
            manifest=json.loads(bundle.read("manifest.json"))
            assert manifest["format"]=="cogniva-content-1"
            assert set(manifest["scopes"])==set(plans.SCOPES)
            snapshot=record["inventory"]
            assert set(snapshot["scopes"])==set(manifest["scopes"])
            assert snapshot["packages"]==len(manifest["packages"])
            for line in bundle.read("workspace/conversations.jsonl").splitlines():
                assert json.loads(line)["persona"] in viking.PROFILES
            assert snapshot["rebuild"]==sum(not p["vectors"] for p in manifest["packages"])
            assert snapshot["rebuild"]==0, "freshly indexed content missing vectors"
            assert snapshot["omitted"]==manifest.get("omittedTurns",0)
            for f in bundle.namelist():
                assert not f.startswith(("/","../")) and "../" not in f
                assert b"test-native" not in bundle.read(f) and pwd.encode() not in bundle.read(f)
            return len(manifest["packages"])
    first=wait_for(id=backup())
    send("plans/download",400,id=first["id"],password="fixture-mismatch")
    print("PASS first-login gate, manual backup without assistant, password and digest. Packs",download(first))
    assert fake("v1/count-model")==before
    with app.connect() as db:
        assert not studio.config(db).get("channels")
        locker.vault("schedulelab","test-native")
        cfg=studio.config(db)
        cfg.update(active=True,model=dict(id="native",provider="custom",url="http://lab:8111/v1",ref="schedulelab"),
                   profile=dict(name="Example",style="",call=""))
        studio.bind(db,cfg,dict(platform="weixin",nonce=studio.qr()["nonce"]))
        studio.handle(db,{},"notify",dict(platform="weixin",binding=studio.config(db)["bindings"]["weixin"]))
    def online():
        with app.connect() as db:return studio.passed(studio.config(db))
    until(online)
    for who in ("personal","workbench"):
        chat=send("studio/chat-new",persona=who)
        send("studio/chat-say",id=chat["id"],value="PLAN-FROM-CHAT-73",persona=who)
    def listing():return send("plans/list")["jobs"]
    def update(op,**fields):
        if "id" in fields:
            fields["revision"]=next(j["revision"] for j in listing() if j["id"]==fields["id"])
        if op=="trigger":fields["request"]=str(uuid.uuid4())
        return send("plans/update",op=op,**fields)
    two=[j for j in listing() if "每周复盘" in j["name"]]
    assert len(two)==2
    a,b=sorted(two,key=lambda j:j.get("persona","")=="workbench")
    assert a["id"]!=b["id"] and b.get("persona")=="workbench"
    assert update("pause",id=b["id"])["state"]=="paused"
    assert next(j for j in listing() if j["id"]==a["id"])["state"]=="scheduled"
    assert update("resume",id=b["id"])["state"]=="scheduled"
    update("edit",id=b["id"],repeat="weekly",week="1",time="00:03")
    assert next(j for j in listing() if j["id"]==b["id"])["next"].endswith("00:03:00+08:00")
    print("PASS AI schedules in separate native profiles, isolated pause, resume and reschedule")
    def completed_attempt(job):
        rows=send("plans/history",id=job)["items"]
        return next((x for x in rows if x["status"]=="completed"),None)
    for native in (a,b):
        assert update("trigger",id=native["id"])["requested"]
    for native in (a,b):
        run=until(lambda:completed_attempt(native["id"]))
        response=send("plans/answer",id=native["id"],execution=run["id"])
        assert response=={"answer":"联调收到 73"}
    send("plans/answer",400,id=a["id"],execution=run["id"])
    print("PASS both real native profiles fired, matching replies only, no prompt or cross-profile access")
    def calls():return studio.http("http://lab:8111/v1/count-model",headers={"X-Lab-Model":"native"})["count"]
    before=calls()
    when=dt.datetime.now(ZoneInfo("Asia/Shanghai"))+dt.timedelta(minutes=2)
    timed=dict(name="Native backup",kind="backup",repeat="once",date=when.date().isoformat(),
               time=when.strftime("%H:%M"),scopes=",".join(plans.SCOPES),request=str(uuid.uuid4()))
    job=update("create",**timed)["id"]
    assert update("create",**timed)["id"]==job
    result=wait_for(job=job)
    assert result["execution"] and download(result)>=1
    assert calls()==before
    history=send("plans/history",id=job)["items"]
    assert len(history)==1 and history[0]["receipt"]==result["id"]
    print("PASS timed no_agent backup, one fire, zero additional inference calls")
    fake("wx-arrive")
    until(lambda:locker.read("weixin-stamp.json",""))
    target=until(lambda:next((m["id"] for m in send("plans/targets")["members"] if m["role"]=="hermes"),None))
    req=dict(notify=send("plans/list")["notify"],name="Fictional river bulletin",kind="agent",prompt="EDITION-73",agent=target,
             repeat="daily",time="08:30",request=str(uuid.uuid4()),edition="1")
    uid=update("create",**req)["id"]
    assert update("trigger",id=uid)["requested"]
    record=wait_for(job=uid)
    assert send("plans/receipts",kind="agent")["total"]==1
    assert send("plans/receipts",kind="backup")["total"]==2
    assert send("plans/history",id=uid)["items"][0]["receipt"]==record["id"]
    assert record["issue"] and "雨量与风向" in viking.Client().read(record["document"])
    assert send("portal/task",id=record["issue"])["document"]==record["document"]
    assert send("knowledge/read",uri=record["document"])["issue"]==record["issue"]
    expected=hashlib.sha256("青岚 · 原文 73".encode()).hexdigest()
    until(lambda:fake("wx-history")["sent"].count(expected)==1,65)
    print("PASS owner schedule to Paperclip, original brief to test inbox and full article to OpenViking")
    until(lambda:wait_for(job=uid).get("delivery")=="sent")
    chat=send("studio/chat-new",persona="workbench")
    seed=uuid.uuid4().hex
    result=send("studio/chat-say",id=chat["id"],persona="workbench",value="WORKSPACE-REPORT-73 CV12-HISTORY-"+seed,
                page=json.dumps(dict(view="home",actions=dict(report="Reports"))))
    assert "[[cogniva:report:"+record["document"]+"]]" in result["answer"]
    assert send("plans/receipts",kind="agent")["total"]==1 and fake("wx-history")["sent"].count(expected)==1
    print("PASS workbench chat -> Hermes MCP -> matching report link, no duplicate issue or push")
    current=dict(type="task",id=record["issue"])
    prior=dict(type="report",id=record["document"])
    feedback=dict(prior,state="opened")
    second=send("studio/chat-say",id=chat["id"],persona="workbench",value="CV12-CONTEXT-73",
                page=json.dumps(dict(view="home",actions=dict(report="Reports",task="Task"),
                                     object=current,previous=prior,feedback=feedback)))
    assert "context-"+hashlib.sha256(json.dumps([seed,current,prior,feedback],sort_keys=True).encode()).hexdigest() in second["answer"]
    print("PASS Hermes retained prior-turn nonce and received distinct object, previous and UI feedback")
    fake("wx-expire")
    with app.connect() as db:
        sample=["青岚第一份"]
        delivery.enqueue(db,sample[0],delivery.address(db),sample[0])
    def states():
        with app.connect() as db:
            return [db.execute("SELECT state FROM forwards WHERE id=?",(delivery.code(k),)).fetchone()[0] for k in sample]
    until(lambda:states()==["contact"],65)
    refused=fake("wx-history")["refused"]
    with app.connect() as db:
        sample.append("青岚第二份")
        delivery.enqueue(db,sample[1],delivery.address(db),sample[1])
    until(lambda:states()==["contact","contact"],65)
    time.sleep(6)
    assert fake("wx-history")["refused"]==refused
    fake("wx-arrive")
    until(lambda:states()==["sent","sent"],65)
    expected=hashlib.sha256("\n\n----\n\n".join(sample).encode()).hexdigest()
    assert fake("wx-history")["sent"].count(expected)==1
    print("PASS stale Weixin fallback, no retry until new context, one exact combined notification")
    parts=[f"第{i}节。"+"青岚站降水样本。"*202+f"第{i}节结束。" for i in (1,2,3)]
    wanted=[hashlib.sha256(part.encode()).hexdigest() for part in parts]
    def landed():return [h for h in fake("wx-history")["sent"] if h in wanted]
    fake("wx-expire-after-first")
    with app.connect() as db:
        long_id=delivery.enqueue(db,"long-report",delivery.address(db),"\n\n".join(parts))
    def long_state():
        with app.connect() as db:
            return tuple(db.execute("SELECT state,resume IS NOT NULL FROM forwards WHERE id=?",(long_id,)).fetchone())
    until(lambda:long_state()==("contact",1),65)
    assert landed()==wanted[:1]
    fake("wx-arrive")
    until(lambda:long_state()==("sent",0),65)
    assert landed()==wanted
    ids=[i for h,i in fake("wx-history")["attempts"] if h==wanted[1]]
    assert len(ids)>=2 and len(set(ids))==1 and ids[0]!=hashlib.sha256(b"").hexdigest()
    print("PASS Weixin expired mid-report, only the remaining chunks resumed under their original IDs")
    for key in (uid,job,a["id"],b["id"]):
        assert update("remove",id=key)["removed"]
    assert not listing() and wait_for(job=uid)["document"]
    print("PASS schedule deletion preserved receipts")
    # Compare to the actual fixture call count rather than a calculated
    # number of LLM steps. Includes delegated runs, cron and title generation.
    import meter,portal
    def balanced():
        meter.CACHE.clear()
        with app.connect() as db:
            ids,profile=portal.identities(db)
            bill=meter.report(db,"Asia/Shanghai",7,ids,profile)
        assert not bill["missing"]
        measured=[r for r in bill["rows"] if r["agent"] in ("hermes","workbench")]
        received=calls()
        return (received>0 and sum(r["input"] for r in measured)==received*30 and
                sum(r["output"] for r in measured)==received*5 and
                received==sum(r["calls"] for r in measured))
    until(balanced,40)
    print("PASS native Hermes ledger vs fixture calls including delegated work. Calls",calls())

    migrated_conversations()

def migrated_conversations():
    # Only the old assistant answer contains the sample. The model fixture
    # returns it only when Hermes actually supplies that prior assistant turn.
    import migration_local
    for persona in ("personal","workbench"):
        cid=uuid.uuid4().hex
        answer="Sample-"+uuid.uuid4().hex
        args=dict(id=cid,persona=persona)
        row=dict(args,title="Imported",folder="",pin=0,archived=0,created=1700000000,
                 turn=1,question="Which sample?",answer=answer,ts=1700000001)
        data=io.BytesIO()
        with zipfile.ZipFile(data,"w") as f:
            f.writestr("workspace/conversations.jsonl",json.dumps(row))
        with app.connect() as db,zipfile.ZipFile(data) as f:
            migration_local.conversations(db,f,migration_local.Result(True))
            db.commit()
            assert not studio.chats(db,"read",args)["chat"]["session"]
            for i in range(2):
                reply=studio.chats(db,"say",dict(args,value="MIGRATE-RECALL "+str(i)))
                assert reply["answer"]=="Remembered "+answer
                db.commit()
            chat=studio.chats(db,"read",args)
            assert len(chat["messages"])==3
            s=chat["chat"]["session"]
            prefix="/p/workbench" if persona=="workbench" else ""
            assert len(studio.native_turns(prefix,s))==3
            assert not studio.native_turns("" if prefix else "/p/workbench",s)
            print("PASS imported answers supplied to two follow-ups in",persona,"and absent in other profile")

if __name__=="__main__":run()
