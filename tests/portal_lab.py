"""Only for an isolated Compose instance with the local fixture service."""
import os, sys, json, secrets, time
from urllib.error import HTTPError
sys.path[:0]=["/app","/app/ops"]
import app, studio, cloud, desktop, meter, portal, locker, viking

def run():
    if (not __debug__ or os.getenv("COGNIVA_TEAM_LAB")!="1" or app.ORIGIN or
        cloud.ORIGIN!="https://audit.invalid" or os.getenv("TEST_MODEL")!="http://lab:8111/v1"):
        raise SystemExit("Disposable team lab required")
    with app.connect() as db:
        if not studio.passed(studio.config(db)) or not studio.config(db).get("active"):
            raise SystemExit("Start the isolated assistant first, for example with schedule_lab.py")
    batch=secrets.token_hex(3)
    c=locker.vault("paperclip-codex")
    h=locker.vault("paperclip-hermes")
    base="companies/"+c["company"]+"/"
    task=desktop.pc(c,base+"issues",dict(title="工坊周报 · "+batch,description="整理纸样记录。",
                       status="done",assigneeAgentId=h["agent"]))
    cost=dict(agentId=c["agent"],issueId=task["id"],provider="lab",model="Paper "+batch,occurredAt=portal.utc(time.time()),
              inputTokens=640,outputTokens=72,billingType="metered_api",costCents="7",idempotencyKey="paper-"+batch)
    desktop.pc(c,base+"cost-events",cost)
    meter.CACHE.clear()
    with app.connect() as db:
        summary=portal.handle(db,"home",{})
        assert not summary["missing"] and summary["metrics"]["joint"]>=1 and summary["metrics"]["trend"][-1]>=1
        assert portal.details(c,dict(id=task["id"]))["title"]==task["title"]
        assert any(t["id"]==task["id"] for t in portal.handle(db,"search",dict(q=batch))["tasks"])
        rows=portal.handle(db,"usage",dict(days="1"))["rows"]
        repeat=portal.handle(db,"usage",dict(days="1"))["rows"]
        r=next(x for x in rows if x["model"]==cost["model"])
        assert r in repeat and r["billed"]
        assert r["input"]==640 and r["output"]==72 and abs(r["metered"]-.49)<.001,r
    print("PASS Paperclip issue, team attribution, dates, search and 712 tokens / 7 cents")
    for role,reason in [("codex","每项工作交付后都希望得到简明说明。"),("dot","多条常规结果可以合并阅读。")]:
        g=locker.vault("gateway-"+role)
        def rpc(method,**args):
            packet={"jsonrpc":"2.0","id":secrets.token_hex(12),"method":method,"params":args}
            res=studio.http("http://paperclip:3100"+g["path"],packet,headers={"Authorization":"Bearer "+g["token"],
                               "Accept":"application/json, text/event-stream"},timeout=80)
            return res["result"]
        name=next(t["name"] for t in rpc("tools/list")["tools"] if t["name"].endswith("profile-note"))
        info=rpc("tools/call",name=name,arguments=dict(topic="工单通知",text=reason,evidence="工坊周报 "+batch,
                    view="different" if role=="dot" else "observation"))
        assert not info.get("isError")
        uri=json.loads(info["content"][0]["text"])["uri"]
        assert reason in viking.Client(role).read(uri)
        try:viking.Client("grok").read(uri)
        except HTTPError as e:assert e.code in (403,404)
        else:raise AssertionError("private preferences visible")
    with app.connect() as db:
        portal.handle(db,"correct",dict(topic="工单通知",text="需要我决定的事立刻告诉我，常规结果可以一起发。"))
        items=portal.handle(db,"perspectives",{})["items"]
        assert {"different","observation","correction"}<={p["kind"] for p in items}
    print("PASS separate native observations, disagreement, owner correction, cross-role denial")

if __name__=="__main__":run()
