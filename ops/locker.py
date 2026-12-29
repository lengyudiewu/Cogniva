"""The bootstrap container alone has access to OpenBao recovery material."""
import json, os, secrets
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler

LINK=Path("/link")
CONTROL=Path("/state")
def location(name):
    # Only the setup container and authenticated web service mount /state.
    return (CONTROL if name in ("studio.json","authority.json") else LINK)/name
def call(path, data=None, token=None, method=None):
    headers={"Content-Type":"application/json"}
    if token:
        headers["X-Vault-Token"]=token
    req=Request("http://openbao:8200/v1/"+path,
                None if data is None else json.dumps(data).encode(),headers,method=method)
    with build_opener(ProxyHandler({})).open(req,timeout=6) as r:
        return json.loads(r.read() or b'{}')

def write(name,data):
    path=location(name)
    tmp=path.with_suffix(".new")
    with tmp.open("w",encoding="utf8") as f:
        json.dump(data,f)
    os.chmod(tmp,0o600)
    if os.geteuid()==0:
        os.chown(tmp,10001,10001)
    tmp.replace(path)

def read(name,default=None):
    try:
        return json.loads(location(name).read_text())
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
    mounts=admin("sys/mounts")["data"]
    if "cabinet/" not in mounts:
        admin("sys/mounts/cabinet",{"type":"kv","options":{"version":"2"}})
    elif mounts["cabinet/"].get("options",{}).get("version")!="2":
        raise RuntimeError("Credential mount is not KV v2")
    if "approle/" not in admin("sys/auth")["data"]:
        admin("sys/auth/approle",{"type":"approle"})
    old=LINK/"studio.json"
    if old.exists():
        # Relocate the existing identity without issuing a second set of credentials.
        if not old.is_file() or old.is_symlink():raise RuntimeError("Unexpected identity file")
        value=json.loads(old.read_text())
        if not read("studio.json"):write("studio.json",value)
        if read("studio.json")!=value:raise RuntimeError("Inconsistent studio identity")
        old.unlink()
    for role,scope in (("studio","read,create,update,delete"),("runner","read")):
        policy='path "assistant/owner/*" { capabilities = '+json.dumps(scope.split(","))+' }'
        if role=="runner":
            policy+='\npath "assistant/owner/paperclip-*" { capabilities = ["deny"] }'
            policy+='\npath "assistant/owner/ov-*" { capabilities = ["deny"] }'
            for profile in ("personal","workbench"):
                policy+='\npath "assistant/owner/ov-'+profile+'" { capabilities = ["read"] }'
            policy+='\npath "assistant/owner/gateway-*" { capabilities = ["deny"] }'
            policy+='\npath "assistant/owner/gateway-hermes" { capabilities = ["read"] }'
        if role=="studio":
            policy+='\npath "cabinet/data/items/*" { capabilities = ["create","read","update"] }'
            policy+='\npath "cabinet/metadata/items/*" { capabilities = ["read","list","delete"] }'
            policy+='\npath "cabinet/delete/items/*" { capabilities = ["update"] }'
            policy+='\npath "cabinet/undelete/items/*" { capabilities = ["update"] }'
        admin("sys/policies/acl/"+role,{"policy":policy})
        path="auth/approle/role/"+role
        admin(path,{"token_policies":[role],"token_no_default_policy":True,
                    "token_ttl":"3m","token_max_ttl":"3m"})
        if not read(role+".json"):
            write(role+".json",dict(role_id=admin(path+"/role-id")["data"]["role_id"],
                                    secret_id=admin(path+"/secret-id",{})["data"]["secret_id"]))
    if Path("/ingest").is_dir():
        # The native log importer can read only its own ordinary business credential.
        for name in ("/ingest","/feed"):
            os.chown(name,10001,10001)
            os.chmod(name,0o700)
        admin("sys/policies/acl/ingest",{"policy":'path "assistant/owner/ov-archive" { capabilities = ["read"] }'})
        role_path="auth/approle/role/ingest"
        admin(role_path,{"token_policies":["ingest"],"token_no_default_policy":True,
                        "token_ttl":"3m","token_max_ttl":"3m"})
        path=Path("/ingest/role.json")
        if not path.exists():
            credential=dict(role_id=admin(role_path+"/role-id")["data"]["role_id"],
                            secret_id=admin(role_path+"/secret-id",{})["data"]["secret_id"])
            save=path.with_suffix(".new")
            save.write_text(json.dumps(credential))
            save.chmod(0o600)
            os.chown(save,10001,10001)
            save.replace(path)
    # Keep existing Paperclip connections valid during upgrades. Only the derived
    # runtime keys are accessible in Hermes. A credential for one role cannot
    # mint the private service tokens for other gateway roles.
    if not read("authority.json"):
        write("authority.json",read("internal.json") or secrets.token_hex(32))
    import hmac
    authority=read("authority.json").encode()
    write("runs.json",hmac.digest(authority,b"cogniva-team-runs","sha256").hex())
    write("internal.json",hmac.digest(authority,b"cogniva-personal-api","sha256").hex())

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

def team_key(scope):
    import hmac
    if scope=="runs":return read("runs.json")
    return hmac.digest(read("authority.json").encode(),("cogniva-team-"+scope).encode(),"sha256").hex()

def channel_learning_key():
    import hmac
    return hmac.digest(read("internal.json").encode(),b"cogniva-channel-learning","sha256").hex()

def workbench_key():
    import hmac
    return hmac.digest(read("internal.json").encode(),b"cogniva-workbench","sha256").hex()

def status_key(profile_key):
    import hmac
    return hmac.digest(profile_key.encode(),b"cogniva-read-status","sha256").hex()

def chat_routes(cfg):
    # Stable aliases distinguish equal model names with different credentials.
    import hashlib
    entries={}
    for m in [cfg.get("model"),*cfg.get("routes",{}).values()]:
        if not m or not m.get("id"):continue
        identity=json.dumps([m.get(k) for k in ("id","native","url","ref")])
        entries["cv-"+hashlib.sha256(identity.encode()).hexdigest()[:20]]=m
    return entries
