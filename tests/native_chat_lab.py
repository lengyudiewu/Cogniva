"""Cross-client, offline and deletion checks for one synthetic Hermes conversation."""
import os,sys,time,uuid
from urllib.error import HTTPError
from unittest.mock import patch
sys.path[:0]=["/app","/app/ops"]
import app,cloud,studio,knowledge,portal

def run():
    if (not __debug__ or os.getenv("COGNIVA_TEAM_LAB")!="1" or app.ORIGIN or
            cloud.ORIGIN!="https://audit.invalid" or os.getenv("TEST_MODEL")!="http://lab:8111/v1"):
        raise SystemExit("Offline fixture required")
    with app.connect() as db:
        cfg=studio.config(db)
        assert cfg["model"]["url"]==os.getenv("TEST_MODEL") and not cfg.get("routes")
        role="workbench"
        assert role in cfg["recall"]
        cid=studio.chats(db,"new",dict(persona=role))["id"]
        db.commit()
        args=dict(id=cid,persona=role)
        studio.chats(db,"say",dict(args,value="View this sample",page="Fixture only"))
        db.commit()
        sid="cogniva-"+cid
        assert studio.chats(db,"read",args)["chat"]["session"]==sid
        marker="Demo-"+uuid.uuid4().hex[:12]
        prefix="/p/workbench"
        studio.gateway(prefix+"/v1/chat/completions",dict(model="hermes",stream=False,
            messages=[dict(role="user",content=marker)]),
            {"X-Hermes-Session-Id":sid,"X-Hermes-Session-Key":"cogniva:"+cid},120)
        for _ in range(2):
            rows=studio.chats(db,"read",args)["messages"]
            db.commit()
            assert [r["question"] for r in rows]==["View this sample",marker]
        with patch.object(studio,"gateway",side_effect=TimeoutError()):
            assert studio.chats(db,"read",args)["messages"]==rows
        assert any(r["id"]==cid for r in portal.handle(db,"search",dict(q=marker))["chats"])
        print("PASS native second client, context stripping, repeat read, offline cache and search")
        uri=knowledge.shelves(role)["sessions"]+"/"+sid
        def mirrored():
            archive=knowledge.handle(db,"read",dict(role=role,uri=uri))
            return any(m["text"]==marker for m in archive["messages"])
        for _ in range(25):
            if mirrored():break
            time.sleep(1)
        assert mirrored()
        studio.chats(db,"archive",args)
        assert studio.chats(db,"read",args)["chat"]["archived"]
        studio.chats(db,"archive",args)
        studio.chats(db,"delete",args)
        db.commit()
        assert not db.execute("SELECT 1 FROM turns WHERE chat=?",(cid,)).fetchone()
        try:studio.gateway(prefix+"/api/sessions/"+sid)
        except HTTPError as e:assert e.code==404
        else:raise AssertionError("Native chat still present")
        assert mirrored()
        print("PASS archive, unarchive and native delete preserve previously authorized OV history")

if __name__=="__main__":run()
