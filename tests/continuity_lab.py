"""Repeatable check after the offline library lab. Keep the same volume and identities."""
import json,os,sys,time,uuid,zipfile

sys.path[:0]=["/app","/app/ops"]
import app,cloud,knowledge,parcels,plans,studio,viking

def until(check):
    end=time.monotonic()+170
    while time.monotonic()<end:
        result=check()
        if result:return result
        time.sleep(2)
    raise AssertionError("Fixture not ready")

def run():
    model=os.getenv("TEST_MODEL")
    if (not __debug__ or os.getenv("COGNIVA_TEAM_LAB")!="1" or app.ORIGIN or
        cloud.ORIGIN!="https://audit.invalid" or model!="http://lab:8111/v1"):
        raise SystemExit("Local team_lab.yml with fixture model required")
    with app.connect() as db:
        cfg=studio.config(db)
        assert cfg["active"] and cfg["model"]["url"]==model and not cfg.get("routes")
        available=knowledge.compatible(cfg,db)
        alias=next(k for k,v in available.items() if v==cfg["model"])
        if cfg.get("recall")!=list(viking.PROFILES) or cfg.get("knowledge")!=cfg["model"]:
            knowledge.configure(db,dict(model=alias,personal="1",workbench="1"))
    def online():
        with app.connect() as db:return studio.passed(studio.config(db))
    until(online)
    for role in viking.PROFILES:
        start="LAB-ARCH-"+role+" "
        with app.connect() as db:
            row=db.execute("""SELECT c.id FROM chats c JOIN chat_options o ON c.id=o.chat
                WHERE o.persona=? AND EXISTS (SELECT 1 FROM turns WHERE chat=c.id AND question=?)
                ORDER BY c.created DESC LIMIT 1""",(role,start+"Hello")).fetchone()
            cid=row[0] if row else studio.chats(db,"new",dict(persona=role))["id"]
            db.commit()
            data=dict(id=cid,persona=role)
            for n,question in enumerate(("Hello","Next")):
                if len(studio.chats(db,"read",data)["messages"])==n:
                    studio.chats(db,"say",dict(data,value=start+question))
                    db.commit()
            view=studio.chats(db,"read",data)
            expected=[s for m in view["messages"] for s in (m["question"],m["answer"])]
            assert expected==[start+"Hello","联调收到 73",start+"Next","联调收到 73"]
            sid=view["chat"]["session"]
            path=("/p/workbench" if role=="workbench" else "")+"/api/sessions/"+sid+"/messages"
            native=studio.gateway(path)["data"]
            assert [m["content"] for m in native if m["role"] in ("user","assistant") and not m.get("tool_calls")]==expected
            uri=knowledge.shelves(role)["sessions"]+"/"+sid
            other=next(p for p in viking.PROFILES if p!=role)
            assert not knowledge.allowed(other,uri)
            def mirrored():
                archive=knowledge.handle(db,"read",dict(role=role,uri=uri))
                return [m["text"] for m in archive["messages"]]==expected
            until(mirrored)
            print("PASS native Hermes and OpenViking agree on two visible turns",role)
    with app.connect() as db:
        notebooks={r for r in viking.AGENTS if knowledge.handle(db,"list",dict(role=r,shelf="notebook"))["items"]}
        assert {"codex","dot"}<=notebooks
    for scope in ("memory","history"):
        with app.connect() as db:
            key=plans.handle(db,"backup",dict(request=str(uuid.uuid4()),scopes=scope))["id"]
        def finished():
            with app.connect() as db:
                state=db.execute("SELECT state FROM occurrences WHERE id=?",(key,)).fetchone()[0]
                assert state in ("queued","working","done")
                return state=="done"
        until(finished)
        with zipfile.ZipFile(parcels.location(key)) as bundle:
            assert not bundle.testzip()
            meta=json.loads(bundle.read("manifest.json"))
            saved=[p for p in meta["packages"] if p["uri"].endswith("/resources/notebook")]
            assert {p["role"] for p in saved}==(notebooks if scope=="memory" else set())
            assert all(p["vectors"] for p in saved)
            text="workspace/conversations.jsonl"
            assert (text in bundle.namelist())==(scope=="history")
            if scope=="history":
                rows=[json.loads(x) for x in bundle.read(text).splitlines()]
                for role in viking.PROFILES:
                    assert any(r["persona"]==role and r["question"]=="LAB-ARCH-"+role+" Next" for r in rows)
            print("PASS backup",scope,"notebooks",len(saved))
if __name__=="__main__":run()
