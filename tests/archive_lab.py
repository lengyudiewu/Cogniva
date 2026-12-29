"""Use only the retained offline lab, with no active capture and no real device."""
import hashlib,os,secrets,sys,time,uuid
from datetime import datetime,timezone

sys.path[:0]=["/app","/app/ops"]
import app,archive,cloud,knowledge,studio,viking

def run():
    if (not __debug__ or os.getenv("COGNIVA_TEAM_LAB")!="1" or app.ORIGIN or
            cloud.ORIGIN!="https://audit.invalid" or os.getenv("TEST_MODEL")!="http://lab:8111/v1"):
        raise SystemExit("Offline team lab required")
    with app.connect() as db:
        assert not archive.active_generation()
        assert studio.config(db)["knowledge"]["url"]==os.getenv("TEST_MODEL")
        db.isolation_level=None
        db.execute("CREATE TEMP TABLE desktop AS SELECT * FROM main.desktop WHERE 0")
        sid=str(uuid.uuid4())
        def pair():
            secret=secrets.token_hex(32)
            fingerprint=hashlib.sha256(secret.encode()).hexdigest()
            db.execute("DELETE FROM temp.desktop")
            db.execute("""INSERT INTO temp.desktop(slot,machine,roots,seen,fingerprint,feed,feed_status)
                VALUES (1,'Lab','["*"]',?,?,'','{}')""",(time.time(),fingerprint))
            assert not archive.poll(db,dict(seen=1),secret)
            return secret,fingerprint[:20]
        lines=[dict(role="user" if n%2==0 else "assistant",text="Codex fixture "+sid[:8]+" "+str(n),
                    timestamp=datetime.now(timezone.utc).isoformat()) for n in range(4)]
        def send(token,offset):
            db.execute("UPDATE temp.desktop SET seen=?",(time.time(),))
            return archive.receive(db,dict(id=sid,offset=offset,items=lines[offset:offset+2]),token)["offset"]
        def denied(token,offset):
            try:send(token,offset)
            except studio.Issue as e:assert str(e)=="api.object_denied"
            else:raise AssertionError("capture without permission")
        def wait_for(count):
            db.commit()  # Release the simulated device request before waiting for OpenViking.
            until=time.monotonic()+120
            while time.monotonic()<until:
                page=knowledge.handle(db,"list",dict(role="archive",shelf="sessions",size="100"))
                for item in page["items"]:
                    if sid not in item["uri"]:continue
                    def fetch(segment):
                        return knowledge.handle(db,"read",dict(role="archive",uri=item["uri"],segment=segment))
                    latest=fetch("")
                    sections=[fetch(s) for s in reversed(latest["segments"])]
                    if not latest["segment"]:sections.append(latest)
                    messages=[(m["role"],m["text"]) for page in sections for m in page["messages"]]
                    if messages==[(line["role"],line["text"]) for line in lines[:count]]:
                        return item["uri"]
                time.sleep(3)
            raise AssertionError(archive.state())
        archive.switch(True)
        try:
            old,key=pair()
            denied(old,0)
            archive.authorize(db,True,key)
            assert send(old,0)==send(old,0)==2
            uri=wait_for(2)
            print("PASS Codex first delivery and duplicate")
            archive.authorize(db,False,"")
            denied(old,2)
            new,key=pair()
            denied(new,2)
            denied(old,2)
            archive.authorize(db,True,key)
            assert send(new,0)==2 and send(new,2)==4
            assert wait_for(4)==uri
            print("PASS revoke, pair, authorize again, native incremental ingest")
        finally:
            archive.switch(False)
        denied(new,2)
        assert wait_for(4)==uri
        print("PASS archive remains readable after pause")

if __name__=="__main__":run()
