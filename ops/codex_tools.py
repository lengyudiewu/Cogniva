"""Hermes native stdio MCP entry. Only task operations, no device enrollment."""
import json
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError
from mcp.server.mcpserver import MCPServer

server=MCPServer("cogniva")
# Tool arguments and stdio request numbers do not identify an inbound
# user message across retries. Never manufacture a replay key from them.
LOOKUP={"send":"codex_list 和 codex_result","dots_send":"dots_list 和 dots_read",
        "grok_send":"grok_list 和 grok_read"}

def uncertain(action):
    if action in LOOKUP:
        return {"unconfirmed":True,"error":f"派单结果未确认。先用 {LOOKUP[action]} 查询原任务，勿重发。"
                "查不到也不能推断未受理，请用户在工作台核对。"}
    return {"error":"工作空间回复未确认。请核对原任务，勿重复提交。"}

def ask(action,**params):
    key=Path("/opt/data/.desktop-access").read_text().strip()
    req=Request("http://web:8080/api/desktop/hermes",json.dumps(dict(action=action,**params)).encode(),
                {"Content-Type":"application/json","X-Assistant":key})
    try:
        with build_opener(ProxyHandler({})).open(req,timeout=20) as f:result=json.load(f)
        if action in LOOKUP and (not isinstance(result,dict) or not result.get("id")
                or params.get("id") and result["id"]!=params["id"]):
            return uncertain(action)
        return result
    except HTTPError as exc:
        try:body=json.load(exc)
        except (OSError,ValueError):body={}
        if not isinstance(body,dict):body={}
        if action in LOOKUP and (exc.code>=500 or exc.code==408 or not body.get("code")
                or body["code"] in ("api.member_unconfirmed","api.paperclip_task")):
            return uncertain(action)
        return {"error":body.get("error") or f"工作空间请求失败（HTTP {exc.code}）"}
    except (OSError,URLError,ValueError):
        return uncertain(action)

@server.tool()
def codex_list(project:str="",active_only:bool=False):
    """列出本机全部已发现的项目、非归档会话及执行中的工单。只问忙碌时用 active_only。"""
    data=ask("status")
    d=data.get("device")
    if not d:return data.get("error","尚未接入本地 Codex")
    jobs=[j for j in data["tasks"] if j["state"] not in ("done","failed","stopped")]
    return {"online":d["online"],"catalogStale":d.get("catalogStale",False),"defaultModel":d.get("defaultModel",""),"models":d.get("models",[]),"allProjects":d["allProjects"],"projects":d["projects"],
            "threads":[t for t in d["threads"] if (not project or t["root"]==project) and
                       (not active_only or t["status"]=="active" or any(j["thread"]==t["id"] for j in jobs))],
            "unconfirmed":[{k:j[k] for k in ("id","number","reason")} for j in data["tasks"]
                           if j.get("unconfirmed") and (not project or project==j["root"])],
            "running":[{k:j[k] for k in ("id","root","thread","state","number")} for j in jobs if not project or project==j["root"]]}

@server.tool()
def codex_assign(project:str,instruction:str,thread_id:str="",model:str=""):
    """用户要求本地 Codex 执行任务时调用。project 使用 codex_list 的完整路径。allProjects 为真时，新任务也可以使用用户指定的本机已有目录，即使尚无会话。续聊指定原 thread_id，新建留空。只有用户明确指定本次模型时才传 model。提交结果不明先查原任务，勿重发。"""
    return ask("send",root=project,prompt=instruction,thread=thread_id,model=model)

@server.tool()
def codex_read(project:str,thread_id:str):
    """向本机请求指定会话的最后回复，返回任务 id。"""
    return ask("read",root=project,thread=thread_id)

@server.tool()
def codex_result(task_id:str):
    """查询本地 Codex 工单的状态和结果。"""
    return ask("result",id=task_id)

@server.tool()
def codex_stop(task_id:str):
    """用户要求停止本次经知衍派发的任务时使用。用 codex_list 返回的 id。"""
    return ask("stop",id=task_id)

@server.tool()
def dots_list(offset:int=0):
    """查看 Dots 的接入状态、本人交办的任务和进展。more 为真时可将 offset 增加 50。"""
    return ask("dots_list",offset=offset)

@server.tool()
def dots_assign(instruction:str,task_id:str=""):
    """将用户交办的任务发给 Dots。追加消息请提供 dots_list 返回的 id。请用 dots_read 查询原文结果。提交结果不明时先查询原任务，勿重发。"""
    return ask("dots_send",id=task_id,prompt=instruction)

@server.tool()
def dots_read(task_id:str):
    """按 dots_list 返回的 id 查看 Dots 任务、进度和原文回复。"""
    return ask("dots_read",id=task_id)

@server.tool()
def grok_list(bot_id:str="",offset:int=0):
    """列出已接入的 Grok Bot 及指定 Bot 的任务和进度。用 bots 中的 id 指定成员，more 为真时可增加 50 翻页。"""
    return ask("grok_list",bot=bot_id,offset=offset)

@server.tool()
def grok_assign(instruction:str,bot_id:str="",task_id:str=""):
    """给 Grok Bot 交办任务。用户指定时从 grok_list 选择 bot_id。未指定时可直接派给统一入口，若提示选择再根据任务选择合适的一位。追加消息填写原任务的 task_id。提交结果不明时先查询原任务，勿重发。"""
    return ask("grok_send",bot=bot_id,id=task_id,prompt=instruction)

@server.tool()
def grok_read(task_id:str,bot_id:str=""):
    """读取 grok_list 中对应成员的工单进度和原文回复。"""
    return ask("grok_read",bot=bot_id,id=task_id)

if __name__=="__main__":server.run()
