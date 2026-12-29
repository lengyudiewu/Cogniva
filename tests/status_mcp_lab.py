"""Offline loopback smoke test. Requires the local Hermes MCP client and its dependencies."""
import asyncio
import io
import hashlib
import uuid
import json
import runpy
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch
from wsgiref.simple_server import make_server, WSGIRequestHandler

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import app, cloud, delivery, engine, knowledge, locker, plans, portal, studio, viking


class Quiet(WSGIRequestHandler):
    def log_message(self,*args):pass


def model(messages,name):
    # Reuse the exact offline lab responder without binding its HTTP server.
    handler=runpy.run_path(str(ROOT/"tests"/"lab.py"))["Lab"]
    fixture=object.__new__(handler)
    raw=json.dumps(dict(model="fixture",messages=messages,tools=[dict(function=dict(name=name))])).encode()
    fixture.path="/v1/chat/completions"
    fixture.headers={"Content-Length":str(len(raw)),"Authorization":"Bearer test-fixture"}
    fixture.rfile,fixture.wfile=io.BytesIO(raw),io.BytesIO()
    fixture.send_response=fixture.send_header=fixture.end_headers=lambda *args:None
    fixture.do_POST()
    return json.loads(fixture.wfile.getvalue())["choices"][0]["message"]


async def check(home):
    from tools.mcp.connection import MCPServerTask
    from tools.mcp.schema import mcp_prefixed_tool_name
    def store(name,text,folder):
        (folder/name).write_text(text,encoding="utf8")
    profile=home/"profiles"/"workbench"
    team=profile.parent/"team"
    cfg=dict(active=True,model=dict(id="fixture"))
    options=dict(_config_version=61,model={},agent={},timezone="UTC",display={},mcp_servers={})
    with patch.multiple(engine,home=home,owned=lambda p:p,store=store,team_key=lambda k:"other",
                        workbench_key=lambda:"fixture"):
        engine.configure_profiles(options,cfg,{},lambda key:dict(token="fixture",path="/lab"))
    settings=json.loads((profile/"config.yaml").read_text(encoding="utf8"))
    assert "workspace" not in options["mcp_servers"]
    assert "workspace" not in json.loads((team/"config.yaml").read_text(encoding="utf8"))["mcp_servers"]
    assert "COGNIVA_STATUS_KEY" not in (team/".env").read_text()
    config=settings["mcp_servers"]["workspace"]
    assert config["url"]=="http://web:8080/internal/workbench/mcp"
    assert config["headers"]=={"Authorization":"Bearer ${COGNIVA_STATUS_KEY}"}
    variables=dict(line.split("=",1) for line in (profile/".env").read_text().splitlines())
    assert variables["COGNIVA_STATUS_KEY"]==locker.status_key("fixture")
    config["headers"]["Authorization"]="Bearer "+variables["COGNIVA_STATUS_KEY"]
    with app.connect() as db:
        db.execute("CREATE TABLE owner(id INTEGER,zone TEXT)")
        db.execute("INSERT INTO owner VALUES(1,'Asia/Shanghai')")
        studio.dbinit(db)
        app.desktop.init(db)
        studio.save(db,cfg)
        plans.schema(db)
        delivery.schema(db)
        cloud.delivery_schema(db)
        db.execute("CREATE TABLE external_members(kind TEXT,agent TEXT,name TEXT)")
        agents=[str(uuid.uuid4()) for _ in range(2)]
        for agent in agents:db.execute("INSERT INTO external_members VALUES(?,?,'Twin')",("grok:"+agent,agent))
        issue=str(uuid.uuid4())
        key="7"*32
        uri=viking.LIBRARY+"/edition-"+key+".md"
        with patch("portal.identities",return_value=({},None)):
            plans.enqueue(db,key,"Lab",dict(kind="agent",agent="fixture",edition=True))
        token=delivery.enqueue(db,"sample","weixin:fixture","fixture")
        db.execute("UPDATE forwards SET state='sent',text=NULL")
        db.execute("UPDATE occurrences SET state='done',document=?,notices=?,issue=?,route=NULL",(uri,token,issue))
    def internal(env,start):
        env["HTTP_HOST"]="web:8080"
        return app.app(env,start)
    with make_server("127.0.0.1",0,internal,handler_class=Quiet) as httpd:
        config["url"]=config["url"].replace("web:8080","127.0.0.1:"+str(httpd.server_port))
        thread=threading.Thread(target=httpd.serve_forever,daemon=True)
        thread.start()
        task=MCPServerTask("workspace")
        try:
            # Never resolve an external application endpoint or real vault credential.
            with patch("tools.mcp.transport._live_endpoint",return_value=None), \
                 patch("tools.mcp.transport._build_http_ssl_verify",return_value=True), \
                 patch.object(locker,"workbench_key",return_value="fixture"), \
                 patch.object(locker,"read",return_value=False),patch.object(plans,"control",return_value={"jobs":[]}):
                await asyncio.wait_for(task.start(config),15)
                tools=await task.session.list_tools()
                assert [t.name for t in tools.tools]==["workspace_status"]
                name=mcp_prefixed_tool_name("workspace",tools.tools[0].name)
                seed=uuid.uuid4().hex
                messages=[dict(role="user",content="WORKSPACE-REPORT-73 CV12-HISTORY-"+seed)]
                request=model(messages,name)
                fn=request["tool_calls"][0]["function"]
                assert fn["name"]==name
                with patch.object(viking,"Client") as client:
                    client.return_value.return_value=dict(uri=uri)
                    response=await task.session.call_tool(tools.tools[0].name,json.loads(fn["arguments"]))
                assert not response.is_error
                report=json.loads(response.content[0].text)
                assert report["zone"]=="Asia/Shanghai" and report["today"][0]["delivery"]["state"]=="sent"
                messages.extend([request,dict(role="tool",content=response.content[0].text)])
                messages.append(model(messages,name))
                assert "[[cogniva:report:"+uri+"]]" in messages[-1]["content"]
                current=dict(type="task",id=issue)
                prior=dict(type="report",id=uri)
                feedback=dict(prior,state="opened")
                page=json.dumps(dict(actions=dict(task="Task",report="Reports"),object=current,
                                     previous=prior,feedback=feedback))
                messages.append(dict(role="user",content=studio.question_with_page("CV12-CONTEXT-73",page)))
                proof="context-"+hashlib.sha256(json.dumps([seed,current,prior,feedback],sort_keys=True).encode()).hexdigest()
                assert model(messages,name)["content"]==proof and model(messages[-1:],name)["content"]!=proof
                async def read(topic,uid):
                    result=await task.session.call_tool("workspace_status",dict(topic=topic,id=uid))
                    assert not result.is_error
                    return json.loads(result.content[0].text)
                with patch.object(cloud,"handle",return_value=dict(phase="pairing",binding="sensitive")):
                    team=await read("team","grok")
                    assert [p["connectionTarget"] for p in team["members"]]==["grok:"+k for k in agents]
                    assert "sensitive" not in json.dumps(team)
                with patch.object(knowledge,"read",return_value=False):
                    routes=(await read("model","extract"))["routes"]
                    assert routes[0]["model"]=="fixture" and routes[1]["mode"]=="off"
                with patch.object(portal,"identities",return_value=({},{"company":"fixture"})), \
                     patch.object(portal,"details",return_value=dict(id=issue,status="done",messages=[])), \
                     patch.object(viking,"Client") as client:
                    client.return_value.return_value=dict(uri=uri)
                    assert (await read("task",issue))["target"]==dict(action="report",id=uri)
                print("PASS all four status topics over Hermes MCP and context proof fixture with negative control")
                bad=await task.session.call_tool("workspace_status",{"topic":"report","action":"trigger"})
                assert bad.is_error
                print("PASS Hermes MCP discovery, report, write rejection and profile isolation")
        finally:
            await task.shutdown()
            httpd.shutdown()
            thread.join()


if __name__=="__main__":
    if not __debug__:raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory() as temp:
        folder=Path(temp)
        with patch.object(app,"STATE",folder),patch.dict(os.environ,dict(HERMES_HOME=temp,HOME=temp,NO_PROXY="*")):
            asyncio.run(check(folder))
