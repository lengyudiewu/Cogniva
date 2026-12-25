"""Localize presentation fields at the web boundary. Stored text and model replies stay verbatim."""
import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "web" / "locales"

@lru_cache(maxsize=1)
def packs():
    result = {}
    for path in sorted(ROOT.glob("*.json")):
        if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", path.stem):
            continue
        try:
            item = json.loads(path.read_text("utf8"))
            if not isinstance(item,dict) or not isinstance(item.get("name"),str) or not isinstance(item.get("messages"),dict):
                continue
            # Messages are plain text. Markup stays in the application's templates.
            if any(not isinstance(v,str) or any(c in v for c in '<>"') for v in item["messages"].values()):
                continue
            result[path.stem] = item
        except (OSError, ValueError):
            continue
    return result

def language(env):
    options = {k.lower():k for k in packs()}
    for part in env.get("HTTP_ACCEPT_LANGUAGE","").split(","):
        tag = part.split(";")[0].strip().lower()
        if tag in options:
            return options[tag]
        base = tag.split("-")[0]
        if base in options:
            return options[base]
        if base == "zh":
            return "zh-CN"
    return "zh-CN"

@lru_cache(maxsize=1)
def bundle():
    return ("const languagePacks="+json.dumps(packs(),ensure_ascii=False,separators=(",",":"))+";\n").encode()

def text(lang, key, params=None):
    values = packs()[lang]["messages"]
    template = values.get(key) or packs()["en"]["messages"].get(key) or packs()["zh-CN"]["messages"].get(key,key)
    return re.sub(r"\{(\w+)\}",lambda m:str((params or {}).get(m[1],m[0])),template)

@lru_cache(maxsize=1)
def native_codes():
    # Older connectors and existing Hermes progress files have Chinese system labels.
    return {v:k for k,v in packs()["zh-CN"]["messages"].items() if k.startswith("api.")}

def system_text(lang, value):
    if not value:
        return value
    code = native_codes().get(value,value)
    if code.startswith("api."):
        return text(lang,code)
    match = re.fullmatch(r"Codex 未接受 ([a-zA-Z0-9/]+) 请求（(-?\d+)）",value)
    if match:
        return text(lang,"api.codex_rejected",dict(method=match[1],status=match[2]))
    return value

def present(lang,path,data):
    if not isinstance(data,dict):
        return data
    if path=="/api/studio/status" and "stage" in data:
        data["stage"]=system_text(lang,data["stage"])
    if path in ("/api/studio/chat-list","/api/studio/chat-read"):
        for item in data.get("items",[data.get("chat")]):
            if item and not item.get("title"):
                item["title"]=text(lang,"ui.new_chat_2")
    if path in ("/api/state","/api/studio/model","/api/studio/profile"):
        channels=(data.get("assistant") or {}).get("channels") or {}
        for k,v in list(channels.items()):
            if k in ("weixin","feishu") and native_codes().get(v) in ("api.personal_wechat","api.feishu_app"):
                channels[k]=system_text(lang,v)
    if path in ("/api/codex/status","/api/codex/history-result"):
        for row in data.get("tasks",[data]):
            if row.get("state") in ("failed","stopped") and row.get("answer"):
                row["answer"]=system_text(lang,row["answer"])
    return data

def failure(lang,code,params=None):
    return json.dumps({"error":text(lang,code,params),"code":code,"params":params or {}},ensure_ascii=False).encode()

