"""Forward the bundled OpenViking hooks as the site's existing archive user."""
from http.client import HTTPConnection, HTTPException, responses
import json
import re
from urllib.parse import urlsplit

import desktop
import viking

PREFIX="/api/desktop/memory"
READ_TOOLS={"find","search","read","list","tree","grep","session_history","glob"}
SESSION=r"/api/v1/sessions/cx-[a-zA-Z0-9_.-]+"
ROUTES={
    "GET":(SESSION+r"(/context)?",r"/api/v1/(system/status|content/read|fs/ls|skills)"),
    "POST":(SESSION+r"/(messages(/batch)?|commit)",r"/api/v1/(search/(find|search|recall)|privacy-configs/(resolve|seal))"),
    "PATCH":(SESSION+"/config",),
}

def mcp_method(payload):
    msg=json.loads(payload)
    if not isinstance(msg,dict):return None
    method=msg.get("method")
    if method in ("initialize","notifications/initialized","ping","tools/list"):return method
    params=msg.get("params")
    if method=="tools/call" and isinstance(params,dict) and params.get("name") in READ_TOOLS:return method
    return None

def read_tools(payload):
    # The upstream transport can return either JSON or one JSON message in SSE.
    def limit(raw):
        msg=json.loads(raw)
        result=msg.get("result",{})
        if "tools" in result:
            result["tools"]=[t for t in result["tools"] if t["name"] in READ_TOOLS]
        return json.dumps(msg).encode()
    if payload.lstrip().startswith(b"{"):return limit(payload)
    return b"".join(b"data: "+limit(line[5:])+b"\n" if line.startswith(b"data:") else line
                    for line in payload.splitlines(keepends=True))

def gateway(env,start,connect):
    def reply(status,data=b"",kind="application/json"):
        start(f"{status} {responses[status]}",[("Content-Type",kind),("Cache-Control","no-store")])
        return [data]
    route=env["PATH_INFO"][len(PREFIX):]
    method=env["REQUEST_METHOD"]
    token=env.get("HTTP_AUTHORIZATION","")
    if not token.startswith("Bearer "):return reply(401)
    with connect() as db:
        device=desktop.memory_device(db,token[7:])
        if not device:return reply(403)
        all_projects=json.loads(device["roots"])==["*"]
    mcp=route=="/mcp"
    if mcp:
        if not all_projects or method not in ("POST","DELETE"):return reply(403)
    elif not any(re.fullmatch(p,route) for p in ROUTES.get(method,())):return reply(403)
    size=int(env.get("CONTENT_LENGTH") or 0)
    if not 0<=size<=16*1024*1024:return reply(413)
    raw=env["wsgi.input"].read(size) if size else None
    rpc=None
    if mcp and method=="POST":
        try:rpc=mcp_method(raw)
        except (TypeError,ValueError):return reply(400)
        if not rpc:return reply(403)
    host=urlsplit(viking.SERVICE)
    conn=HTTPConnection(host.hostname,host.port,timeout=60)
    try:
        headers={"X-API-Key":viking.Client("archive").key,"X-OpenViking-Agent":"archive",
                 "Content-Type":"application/json","Accept":"application/json, text/event-stream" if mcp else "application/json"}
        for name in ("X-OpenViking-Actor-Peer","MCP-Protocol-Version","Idempotency-Key"):
            value=env.get("HTTP_"+name.upper().replace("-","_"))
            if value:headers[name]=value
        if env.get("QUERY_STRING") and method=="GET":route+="?"+env["QUERY_STRING"]
        conn.request(method,route,raw,headers)
        res=conn.getresponse()
        payload=res.read()
        if rpc=="tools/list" and res.status==200:payload=read_tools(payload)
        return reply(res.status,payload,res.getheader("Content-Type","application/json"))
    except (OSError,HTTPException,ValueError):
        return reply(502)
    finally:
        conn.close()
