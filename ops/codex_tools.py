"""Hermes native stdio MCP entry. Only task operations, no device enrollment."""
import json
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
from mcp.server.mcpserver import MCPServer

server=MCPServer("cogniva")
def ask(action,**params):
    key=Path("/opt/data/.desktop-access").read_text().strip()
    req=Request("http://web:8080/api/desktop/hermes",json.dumps(dict(action=action,**params)).encode(),
                {"Content-Type":"application/json","X-Assistant":key})
    try:
        with build_opener(ProxyHandler({})).open(req,timeout=20) as f:return json.load(f)
    except HTTPError as exc:
        return {"error":json.load(exc).get("error","工作空间不可用")}

@server.tool()
def codex_list(project:str="",active_only:bool=False):
    """列出本机全部已发现的项目、非归档会话及执行中的工单。只问忙碌时用 active_only。"""
    data=ask("status")
    d=data.get("device")
    if not d:return data.get("error","尚未接入本地 Codex")
    jobs=[j for j in data["tasks"] if j["state"] not in ("done","failed","stopped")]
    return {"online":d["online"],"allProjects":d["allProjects"],"projects":d["projects"],
            "threads":[t for t in d["threads"] if (not project or t["root"]==project) and
                       (not active_only or t["status"]=="active" or any(j["thread"]==t["id"] for j in jobs))],
            "running":[{k:j[k] for k in ("id","root","thread","state","number")} for j in jobs if not project or project==j["root"]]}

@server.tool()
def codex_assign(project:str,instruction:str,thread_id:str=""):
    """用户要求本地 Codex 执行任务时调用。project 使用 codex_list 的完整路径。allProjects 为真时，新任务也可以使用用户指定的本机已有目录，即使尚无会话。续聊指定原 thread_id，新建留空。"""
    return ask("send",root=project,prompt=instruction,thread=thread_id)

@server.tool()
def codex_read(project:str,thread_id:str):
    """向本机请求指定会话的最后回复，返回任务 id。"""
    return ask("read",root=project,thread=thread_id)

@server.tool()
def codex_result(task_id:str):
    """查询本地 Codex 工单的状态和结果。"""
    data=ask("status")
    return next((j for j in data.get("tasks",[]) if task_id in [j["id"],j["number"]]),{"error":"未找到工单"})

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
    """将用户交办的任务发给 Dots。追加消息请提供 dots_list 返回的 id。结果由已配置的通知通道原文转交。"""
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
    """给 Grok Bot 交办任务。用户指定时从 grok_list 选择 bot_id。未指定时可直接派给统一入口，若提示选择再根据任务选择合适的一位。追加消息填写原任务的 task_id。"""
    return ask("grok_send",bot=bot_id,id=task_id,prompt=instruction)

@server.tool()
def grok_read(task_id:str,bot_id:str=""):
    """读取 grok_list 中对应成员的工单进度和原文回复。"""
    return ask("grok_read",bot=bot_id,id=task_id)

if __name__=="__main__":server.run()
