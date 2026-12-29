"""Run in a disposable, initialized team_lab web service. No seeding of OV memory."""
import secrets
import sys
from auto_native_lab import LAB, app, autolearn, check, knowledge, studio, viking, wait_for
from learning_lab import fixture_gateway


def run():
    check(sys.argv[1:] in ([],["--prepare-restart"],["--check-restart"]),"unexpected arguments")
    with app.connect() as db, autolearn.launch(app.connect):
        def api(action,**params):
            return knowledge.handle(db,action,params)

        def guard():
            cfg=studio.config(db)
            check(not cfg.get("channels") and cfg.get("active"),"isolated assistant expected")
            for route in [cfg.get("model"),cfg.get("knowledge"),*cfg.get("routes",{}).values()]:
                check(route and route.get("url")==LAB and route["id"]=="native","unexpected inference route")
            return cfg

        def switch(enabled):
            guard()
            api("automatic",enable="1" if enabled else "0")
            db.commit()
            check(api("settings")["automatic"]==enabled,"automatic setting readback")

        def search(mode):
            api("document-search",mode=mode)
            db.commit()
            check(api("settings")["documentSearch"]==mode,"search mode readback")

        def ids():
            return {r[0] for r in db.execute("SELECT session FROM learning_receipts")}

        def learned(before,role,kind,label,stamp):
            db.commit()
            delta=wait_for("commit receipt",lambda:ids()-before)
            check(len(delta)==1,"expected one native commit receipt")
            sid=next(iter(delta))
            item=db.execute("SELECT role,kind,source,task FROM learning_receipts WHERE session=?",(sid,)).fetchone()
            check(tuple(item[:2])==(role,kind) and label in item[2] and item[3],"source identity")
            native=viking.Client(role)
            check(native("sessions/"+sid)["commit_count"]==1,"commit count")
            def completed():
                task=native("tasks/"+item[3])
                check(task["status"] not in ("failed","cancelled"),"native commit failed")
                return task if task["status"]=="completed" else None
            task=wait_for("native task "+sid,completed,180)
            check(task["result"].get("agent_evolution_enabled"),"agent evolution unavailable")
            source=api("learning-source",session=sid)
            check(source["role"]==role and stamp in str(source["messages"]),"wrong archived text")
            row=next(r for r in api("recent-learning")["items"] if r["session"]==sid)
            check(row["state"]=="completed" and row["changes"],"no verified experience changes in commit diff")
            targets=[m for m in row["changes"] if m["role"]==role and m["change"]=="adds"]
            check(len(targets)==1,"new experience not bound to this receipt")
            uri=targets[0]["uri"]
            text=api("learned-experience",role=role,uri=uri)["messages"][0]["text"]
            check(stamp in text,"wrong experience contents")
            print("PASS",kind,role,sid,"native receipt, source and linked experience",uri,flush=True)
            return uri

        cfg=guard()
        check(not any(cfg.get(k) for k in ("autoLearning","recall","learning")),"initially off required")
        autolearn.schema(db)
        db.commit()
        prior=api("settings")["documentSearch"]
        call=fixture_gateway()  # guards on team_lab, audit.invalid, TEST_MODEL and private origin
        if sys.argv[1:]==["--prepare-restart"]:
            check(prior=="combined","expected default before restart test")
            search("literal")
            print("Prepared text-only mode. Restart the isolated web service, then run --check-restart.")
            return
        if sys.argv[1:]==["--check-restart"]:
            check(prior=="literal","text-only mode did not persist")
            search("combined")
            print("PASS text-only mode retained on reopening, restored default")
            return
        doc,case=secrets.token_hex(5),secrets.token_hex(5)
        doc_token,case_token="NET-"+secrets.token_hex(6),"NET-"+secrets.token_hex(6)
        title="Owner-"+doc
        correction="CVFIX-"+case+"/dot 纠正纸箱报价，扣除包装后按净重计算。 "+case_token
        work=dict(reference="quote-"+case,task="复核纸箱报价 "+case,result=correction)
        try:
            switch(True)
            before=ids()
            document=api("save",kind="report",title=title,
                         text="CVFIX-"+doc+"/owner 纸箱报价请按净重。 "+doc_token+" DOC."+doc)
            personal=learned(before,"owner","document",title,doc_token)
            check(not document["shared"],"private report unexpectedly shared")
            call("dot","learning-read",True,uri=personal)
            search("literal")
            query=dict(shelf="library",kind="report",author="owner",query="DOC."+doc)
            check([r["uri"] for r in api("list",**query)["items"]]==[document["uri"]],"native literal lookup")
            check(not api("list",**dict(query,query="DOC+"+doc))["items"],"unexpected approximate match")
            search("combined")
            check(document["uri"] in [r["uri"] for r in api("list",**query)["items"]],"combined search restore")
            print("PASS owner-only document and native search modes",flush=True)

            before=ids()
            first=call("dot","task-outcome",**work)
            check(first["status"]=="accepted","member submission")
            uri=learned(before,"dot","outcome",work["reference"],case_token)
            call("grok","learning-read",True,uri=uri)
            wait_for("member retrieval",lambda:any(r["uri"]==uri for r in
                     call("dot","learning-find",query="纸箱报价 "+case)["items"]),90)
            follow=dict(reference="next-"+case,task="纸箱报价 CVASK-"+case+"，第二批按什么口径？")
            check(case_token not in str(follow),"task already contains answer")
            reused=call("dot","experience-apply",uri=uri,**follow)
            check(case_token in reused["content"] and "净重" in reused["content"],"missing correction")
            native=viking.Client("dot")
            transcript=native("sessions/"+reused["session"]+"/context")["messages"]
            part=transcript[-1]["parts"][0]
            check(part["tool_input"]["uri"]==uri and case_token in part["tool_output"],"untracked read")
            # The downstream calculation is this synthetic worker's deterministic policy.
            # It must use the text fetched by the actual member gateway.
            weight=120-20 if "按净重" in reused["content"] else 120
            check(weight==100,"did not apply correction")
            reply=call("dot","task-outcome",**follow,result=f"第二批计价重量 {weight} 千克。")
            check(reply["session"]==reused["session"] and reply["status"]=="accepted","outcome linkage")
            check(native("sessions/"+reply["session"])["commit_count"]==1,"duplicate member commit")
            check(reply["session"]!=first["session"],"distinct task reused correction session")
            print("PASS Paperclip member read, tracked application and result on a distinct task",flush=True)

            # A previously submitted commit may finish while paused. Its terminal
            # status must not be mistaken for a new automatic submission.
            before=ids()
            check(reply["session"] in before,"missing in-flight receipt")
            switch(False)
            def follow_complete():
                state=native("tasks/"+reply["task"])["status"]
                check(state not in ("failed","cancelled"),"follow-up result failed")
                return state=="completed"
            wait_for("second task processing",follow_complete,180)
            record=api("learning-source",session=reply["session"])
            check(any(m["role"]=="assistant" and "100" in m["text"] for m in record["messages"]),
                  "follow-up source lacks corrected result")
            check(before==ids(),"new submission while settling earlier work")
            paused=dict(work,reference="paused-"+case)
            check(call("dot","task-outcome",**paused).get("enabled") is False,"paused member")
            api("save",kind="report",title="Paused-"+doc,text="暂停期资料 "+doc)
            db.commit()
            check(ids()==before,"submission on pause")
            print("PASS pre-pause receipt settled without new work",reply["session"],flush=True)
            check(case_token in str(api("learned-experience",role="dot",uri=uri)),"prior experience lost")
            switch(True)
            check(ids()==before,"history backfilled")
            check(knowledge.existing_session(native,knowledge.task_session("dot",paused["reference"])) is None,
                  "native task session created while paused")
            check(case_token in call("dot","learning-read",uri=uri)["content"],"experience not retained")
            print("PASS pause, no backfill, retained prior experience and cross-identity denials",flush=True)
        finally:
            db.rollback()
            if studio.config(db).get("autoLearning"):switch(False)
            search(prior)
            print("Learning off, previous search restored. Fixture documents, tasks and receipts retained.",flush=True)


if __name__=="__main__":run()
