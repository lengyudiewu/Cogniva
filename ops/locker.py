"""The bootstrap container alone has access to OpenBao recovery material."""
import json, os, secrets
from pathlib import Path
from urllib.request import Request, urlopen, build_opener, ProxyHandler
from urllib.error import HTTPError

LINK=Path("/link")
def call(path, data=None, token=None, method=None):
    headers={"Content-Type":"application/json"}
    if token:
        headers["X-Vault-Token"]=token
    req=Request("http://openbao:8200/v1/"+path,
                None if data is None else json.dumps(data).encode(),headers,method=method)
    with build_opener(ProxyHandler({})).open(req,timeout=6) as r:
        return json.loads(r.read() or b'{}')

def write(name,data):
    path=LINK/name
    tmp=path.with_suffix(".new")
    with tmp.open("w",encoding="utf8") as f:
        json.dump(data,f)
    os.chmod(tmp,0o600)
    if os.geteuid()==0:
        os.chown(tmp,10001,10001)
    tmp.replace(path)

def read(name,default=None):
    try:
        return json.loads((LINK/name).read_text())
    except FileNotFoundError:
        return default

def desktop_key():
    import hmac
    return hmac.digest(read("internal.json").encode(),b"cogniva-codex-tools","sha256").hex()

def provision():
    LINK.chmod(0o700)
    os.chown(LINK,10001,10001)
    master=json.loads(Path('/recovery/initial.json').read_text())['root_token']
    def admin(path, data=None):
        return call(path,data,master)
    if 'assistant/' not in admin("sys/mounts")["data"]:
        admin("sys/mounts/assistant",{"type":"kv","options":{"version":"1"}})
    if "approle/" not in admin("sys/auth")["data"]:
        admin("sys/auth/approle",{"type":"approle"})
    for role,scope in (("studio","read,create,update,delete"),("runner","read")):
        policy='path "assistant/owner/*" { capabilities = '+json.dumps(scope.split(","))+' }'
        admin("sys/policies/acl/"+role,{"policy":policy})
        path="auth/approle/role/"+role
        admin(path,{"token_policies":[role],"token_no_default_policy":True,
                    "token_ttl":"3m","token_max_ttl":"3m"})
        if not read(role+".json"):
            write(role+".json",dict(role_id=admin(path+"/role-id")["data"]["role_id"],
                                    secret_id=admin(path+"/secret-id",{})["data"]["secret_id"]))
    if not read("internal.json"):
        write("internal.json",secrets.token_hex(32))

def vault(key,value=None,*,erase=False,role="studio"):
    token=call("auth/approle/login",read(role+".json"))["auth"]["client_token"]
    path="assistant/owner/"+key
    if erase:
        call(path,token=token,method="DELETE")
    elif value is not None:
        call(path,{"value":value},token)
    else:
        return call(path,token=token)["data"]["value"]

if __name__=="__main__":
    provision()

def workbench_key():
    import hmac
    return hmac.digest(read("internal.json").encode(),b"cogniva-workbench","sha256").hex()

def chat_routes(cfg):
    # Stable aliases distinguish equal model names with different credentials.
    import hashlib
    entries={}
    for m in [cfg.get("model"),*cfg.get("routes",{}).values()]:
        if not m or not m.get("id"):continue
        identity=json.dumps([m.get(k) for k in ("id","native","url","ref")])
        entries["cv-"+hashlib.sha256(identity.encode()).hexdigest()[:20]]=m
    return entries
