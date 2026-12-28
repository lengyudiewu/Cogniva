"""Short-lived installation only. App and assistant use ordinary OpenViking users."""
import json
import locker
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from locker import vault, team_key, write
from viking import ACCOUNT, LIBRARY, INBOX, COMPILED, AGENTS, READERS, PRIVATE, Client, SERVICE, request

def ready():
    for _ in range(100):
        try:
            with urlopen(SERVICE+"/ready",timeout=2) as response:
                if response.status==200:
                    return
        except (URLError, TimeoutError):
            pass
        time.sleep(1)
    raise RuntimeError("OpenViking unavailable")

def provision():
    # A previous successful bootstrap cannot attest to this run's ACL checks.
    if locker.read("knowledge-ready.json"):write("knowledge-ready.json",False)
    ready()
    config=json.loads(Path("/archive/ov.conf").read_text())
    key=config["server"]["root_api_key"]
    if config.get("vlm",{}).get("api_base")=="http://web:8080/internal/knowledge/v1":
        vault("ov-compile",config["vlm"]["api_key"])
    def admin(route, data=None):
        return request(key,"provision","admin/accounts"+route,data,timeout=60)["result"]
    prefix="/"+ACCOUNT
    accounts=admin("")
    if not any(a["account_id"]==ACCOUNT for a in accounts):
        # The private endpoint has no inference provider until the owner selects one.
        credential=dict(provider="openai",api_base="http://web:8080/internal/knowledge/v1",
                        api_key=team_key("ov-inference"))
        settings=dict(vlm=dict(model="knowledge",credentials=[credential]),
                      acl=dict(enabled=True),agent_evolution=dict(enabled=True))
        admin("",dict(account_id=ACCOUNT,admin_user_id="custodian",settings=settings))
    active=admin(prefix+"/configuration")["settings"]
    if not active.get("acl",{}).get("enabled"):
        raise RuntimeError("Knowledge ACL must be enabled")
    users={u["user_id"] for u in admin(prefix+"/users")}
    for user in READERS:
        if user not in users:
            token=admin(prefix+"/users",dict(user_id=user,role="user"))["user_key"]
            vault("ov-"+user,token)
        else:
            # A missing secret is a restore problem. Never rotate a user's key on re-run.
            Client(user)("fs/stat",uri="viking://user/"+user)
    owner=Client()
    def folder(uri,acl):
        created=False
        try:
            if owner("fs/stat",uri=uri).get("isDir") is not True:
                raise RuntimeError("Knowledge path is not a directory: "+uri)
        except HTTPError as e:
            if e.code!=404:
                raise
            owner("fs/mkdir",dict(uri=uri,acl=acl))
            created=True
        # OV 0.5.10 resolves an unindexed node through its parent. Only a
        # fresh mkdir may briefly report that exact snapshot, never success.
        parent=PRIVATE["entries"] if uri.startswith(INBOX+"/") else [{"principal":"user:*","level":"manage"}]
        expected=acl["entries"]
        def exact(entries):
            return isinstance(entries,list) and len(entries)==len(expected) and all(e in entries for e in expected)
        deadline=time.monotonic()+60
        delay=.2
        while (left:=deadline-time.monotonic())>0:
            perms=owner("acl",uri=uri,timeout=min(25,left))
            left=deadline-time.monotonic()
            if left<=0:break
            same=perms.get("uri")==uri
            if (same and perms.get("acl_mode")=="restricted" and exact(perms.get("direct_entries"))
                and exact(perms.get("effective_entries"))):
                return
            if not (same and created and perms.get("acl_mode")=="inherit" and perms.get("direct_entries")==[]
                    and perms.get("inherited_entries")==parent and perms.get("effective_entries")==parent):
                raise RuntimeError("Knowledge directory permission mismatch: "+uri)
            time.sleep(min(delay,left))
            delay=min(1,delay*2)
        raise RuntimeError("Knowledge directory permission timeout: "+uri)
    folder(LIBRARY, PRIVATE)
    folder(INBOX, PRIVATE)
    folder(COMPILED, PRIVATE)
    for user in AGENTS:
        grant={"principal":"user:"+user,"level":"write"}
        folder(INBOX+"/"+user,dict(acl_mode="restricted",entries=[*PRIVATE["entries"],grant]))
    write("knowledge-ready.json",dict(version=1))
