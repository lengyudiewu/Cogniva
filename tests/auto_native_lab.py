"""Disposable team_lab only. Run inside web with /audit mounted. No mocks or seeded memories."""
import os
import secrets
import sys
import time
from urllib.error import HTTPError

sys.path[:0]=["/app","/app/ops"]
import app, autolearn, cloud, knowledge, studio, viking

LAB="http://lab:8111/v1"
ROLE="workbench"


def check(ok,what):
    if not ok:raise AssertionError(what)


def wait_for(label,probe,seconds=100):
    deadline=time.monotonic()+seconds
    while True:
        result=probe()
        if result:return result
        if time.monotonic()>=deadline:raise AssertionError("timeout: "+label)
        time.sleep(1)


def run():
    if (not __debug__ or os.getenv("COGNIVA_TEAM_LAB")!="1" or
            os.getenv("TEST_MODEL")!=LAB or cloud.ORIGIN!="https://audit.invalid"):
        raise SystemExit("Requires isolated tests/lab.yml + tests/team_lab.yml")
    with app.connect() as db, autolearn.launch(app.connect):
        def api(action,**args):
            return knowledge.handle(db,action,args)

        def guarded():
            cfg=studio.config(db)
            check(cfg.get("active") and not cfg.get("channels"),"isolated active assistant with no channels required")
            for route in [cfg.get("model"),cfg.get("knowledge"),*cfg.get("routes",{}).values()]:
                check(route and route.get("url")==LAB and route.get("id")=="native","unexpected inference route")
            check(cfg.get("knowledgeMode","follow")=="follow","expected extraction to follow primary")
            return cfg

        cfg=guarded()
        check(not any(cfg.get(k) for k in ("autoLearning","learning","recall")),"learning must initially be off")
        settings=api("settings")
        check(settings["ready"] and settings["model"] and not settings["automatic"],"knowledge not ready")
        autolearn.schema(db)
        db.commit()
        c=viking.Client(ROLE)
        batch=secrets.token_hex(5)
        mark="NET-"+secrets.token_hex(6)
        key="CVFIX-"+batch
        question="纸箱报价 "+batch+" CVASK-"+batch+" 应按什么重量报价？"
        correction=key+" 纠正纸箱报价 "+batch+"，改用净重，先扣除包装重量。核对码 "+mark
        check(mark not in question and key not in question,"query contamination")
        print("AUTO-LAB run",batch,flush=True)

        def toggle(enabled):
            if enabled:guarded()
            check(api("automatic",enable="1" if enabled else "0")["automatic"]==enabled,"toggle response")
            db.commit()
            check(api("settings")["automatic"]==enabled,"toggle readback")

        def say(text,role=ROLE):
            guarded()
            cid=studio.chats(db,"new",dict(persona=role))["id"]
            db.commit()
            answer=studio.chats(db,"say",dict(id=cid,persona=role,value=text))["answer"]
            db.commit()
            row=db.execute("SELECT question,answer FROM turns WHERE chat=?",(cid,)).fetchone()
            check(tuple(row)==(text,answer),"actual user text must be retained without recall wrapper")
            return cid,answer

        def receipts():
            return {r[0] for r in db.execute("SELECT session FROM learning_receipts")}

        def sessions():
            try:
                rows=c.ls(knowledge.shelves(ROLE)["sessions"],limit=100,sort_by="mtime",sort_order="desc")["result"]
            except HTTPError as exc:
                if exc.code==404:return set()
                raise
            return {r["uri"] for r in rows if "/sessions/cv-auto-" in r["uri"]}

        def unchanged(before):
            check((receipts(),sessions())==before,"excluded/paused input created a learning receipt or native session")

        before=receipts(),sessions()
        check("GROSS" in say(question)[1],"baseline or lab.py patch missing")
        unchanged(before)
        print("PASS off baseline",flush=True)
        try:
            toggle(True)
            for text in ("仅这次使用 CVCHECK-"+batch,"CVCHECK-"+batch+" password=synthetic-only"):
                check("CONTROL-ACK" in say(text)[1],"control message not handled")
                unchanged(before)
            print("PASS one-time and synthetic secret excluded",flush=True)
            cid,reply=say(correction)
            check("CORRECTION-ACK" in reply,"correction not acknowledged")
            delta=wait_for("correction receipt",lambda:receipts()-before[0])
            check(len(delta)==1,"expected one new receipt")
            sid=next(iter(delta))
            row=db.execute("SELECT role,kind,source,task,state FROM learning_receipts WHERE session=?",(sid,)).fetchone()
            check(tuple(row[:2])==(ROLE,"conversation") and key in row[2] and cid[:8] in row[2],"wrong source")
            check(row[3] and row[4]=="accepted","missing native task id or unconfirmed submission")
            check(c("sessions/"+sid)["commit_count"]==1,"duplicate/missing commit")
            def done():
                info=c("tasks/"+row[3])
                check(info["status"] not in ("failed","cancelled"),"native extraction failed")
                return info if info["status"]=="completed" else None
            task=wait_for("OV task",done,180)
            result=task.get("result") or {}
            print("PASS native task",sid,row[3],task["status"],"memory types",result.get("effective_memory_types"),
                  "counts",result.get("memories_extracted"),flush=True)
            check(result.get("agent_evolution_enabled") and not result.get("agent_memory_skip_reason"),"agent extraction disabled")
            source=api("learning-source",session=sid)
            check(source["role"]==ROLE and [(m["role"],m["text"]) for m in source["messages"]]==
                  [("user",correction),("assistant",reply)],"native source differs from submitted turn")
            history=api("recent-learning")
            check(any(r["session"]==sid and r["state"]=="completed" for r in history["items"]),"UI receipt mismatch")
            print("PASS original source and UI receipt",flush=True)
            def learned():
                return next((m for m in api("recent-learning")["memories"] if
                             m["role"]==ROLE and batch in m["uri"]),None)
            memory=wait_for("new experience (inspect AUTO-LAB cases/trajectories/experiences stages)",learned,75)
            content=api("learned-experience",role=ROLE,uri=memory["uri"])["messages"][0]["text"]
            check(mark in content and key in content,"new experience lacks correction marker")
            check(mark not in autolearn.recall(studio.config(db),"personal",question),"identity leak")
            wait_for("native search index",lambda:mark in autolearn.recall(studio.config(db),ROLE,question),90)
            print("PASS new experience and same-role search",memory["uri"],flush=True)
            prior=receipts()
            other,reply=say(question)
            wait_for("new session receipt",lambda:receipts()-prior)
            check(other!=cid and mark in reply,"new-session answer did not apply the retrieved correction")
            print("PASS actual new-session answer adopted private random marker",flush=True)
            toggle(False)
            before=receipts(),sessions()
            check("CONTROL-ACK" in say("CVCHECK-"+batch+" 暂停期纸箱记录")[1],"paused control")
            unchanged(before)
            toggle(True)
            unchanged(before)
            check(mark in autolearn.recall(studio.config(db),ROLE,question),"prior experience lost after resume")
            check(mark in say(question)[1],"resume failed to reuse prior experience")
            check(len(wait_for("resumed receipt",lambda:receipts()-before[0]))==1 and len(sessions()-before[1])==1,"backfill or missing new session")
            print("PASS pause, resume and no backfill",flush=True)
        finally:
            db.rollback()
            if studio.config(db).get("autoLearning"):toggle(False)
            check(not studio.config(db).get("autoLearning"),"learning still active")
            print("Learning OFF. Synthetic chats, memories and receipts retained for inspection.",flush=True)


if __name__=="__main__":run()
