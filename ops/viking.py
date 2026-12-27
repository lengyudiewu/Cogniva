"""Small client for the pinned OpenViking HTTP API. Keys never cross the browser boundary."""
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from locker import vault

SERVICE = "http://openviking:1933"
ACCOUNT = "cogniva"
LIBRARY = "viking://resources/library"
INBOX = "viking://resources/notes"
COMPILED = "viking://resources/compiled"
AGENTS = ("hermes", "codex", "dot", "grok")
PROFILES = ("personal", "workbench")
READERS = ("owner", *PROFILES, *AGENTS, "archive")
PRIVATE = {"acl_mode":"restricted", "entries":[{"principal":"user:owner","level":"manage"}]}
SHARED = {"acl_mode":"restricted", "entries":[*PRIVATE["entries"], {"principal":"user:*","level":"read"}]}

class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def request(key, user, route, data=None, method=None, timeout=25, submission=None, **params):
    query = urlencode({k:v for k,v in params.items() if v is not None}, doseq=True)
    req = Request(SERVICE + "/api/v1/" + route + ("?" + query if query else ""),
                  None if data is None else json.dumps(data,ensure_ascii=False).encode(),
                  {"Content-Type":"application/json","X-API-Key":key,"X-OpenViking-Agent":user},
                  method=method)
    if submission:req.add_header("Idempotency-Key",submission)
    with build_opener(ProxyHandler({}),Direct()).open(req,timeout=timeout) as response:
        envelope=json.load(response)
    if envelope.get("status") != "ok":
        raise RuntimeError("OpenViking request failed")
    return envelope

class Client:
    def __init__(self, user="owner"):
        if user not in READERS:
            raise ValueError("Unknown knowledge identity")
        self.user=user
        self.key=vault("ov-"+user)

    def raw(self, route, *args, **kw):
        return request(self.key,self.user,route,*args,**kw)

    def __call__(self, route, *args, **kw):
        return self.raw(route,*args,**kw).get("result")

    def read(self, uri):
        return self("content/read",uri=uri)

    def ls(self, uri, **kw):
        return self.raw("fs/ls",uri=uri,output="original",include_tags="true",**kw)

    def snapshot(self,uri,commit):
        # snapshot/show returns binary file content rather than the usual JSON
        # envelope. Use the same private endpoint and the same ordinary identity.
        query=urlencode(dict(path=uri,target_ref=commit,raw="true"))
        req=Request(SERVICE+"/api/v1/snapshot/show?"+query,
                    headers={"X-API-Key":self.key,"X-OpenViking-Agent":self.user})
        with build_opener(ProxyHandler({}),Direct()).open(req,timeout=25) as res:
            if res.headers.get_content_type()!="application/octet-stream":
                raise ValueError("Unexpected snapshot response")
            return res.read().decode("utf-8")

    def write(self, uri, text, *, acl, tags, version=None, wait=True):
        # A supplied text is already a finished document. Do not generate a second summary.
        data=dict(uri=uri,content=text,mode="create" if version is None else "replace",
                  wait=wait,processing_mode="vectors_only",tags=tags,acl=acl)
        if version is not None:
            data["expected_timestamp_version"]=version
        if self.user=="owner" and path_ok(uri,[LIBRARY]):data["use_snapshot"]=True
        return self("content/write",data,timeout=75)

def path_ok(uri,roots):
    if not isinstance(uri,str) or len(uri)>1800 or re.search(r'[\\?#%\x00-\x1f\x7f]',uri):
        return False
    return any(uri.startswith(root+"/") and all(p and not p.startswith(".") for p in
               uri[len(root)+1:].split("/")) for root in roots)
