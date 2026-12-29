"""Build the offline Codex runtime from a local checkout of OpenViking v0.5.10."""
import json
from pathlib import Path
import posixpath
import re
import subprocess
import sys

REV = "99824bb7179d3963b83e48dc147426f0e25a516b"
HERE = Path(__file__).resolve().parent
BASE = "examples/agent-hook-plugin/"

def package(repo):
    def read(name):
        data = subprocess.check_output(["git","-C",repo,"show",REV+":"+name])
        return data.decode("utf-8")
    files = {}
    def add(name, data):
        files["plugin/"+name] = data if isinstance(data,str) else json.dumps(data,indent=2)
    def include(name):
        if "plugin/"+name in files:return
        source = read(BASE + name)
        add(name, source)
        for dep in re.findall(r'''(?:from\s+|import\s*\(?\s*)["'](\.[^"']+\.mjs)["']''',source):
            include(posixpath.normpath(posixpath.join(posixpath.dirname(name),dep)))
    for entry in ("hosts/index.mjs","hosts/codex/host.mjs","scripts/hook.mjs","servers/mcp-proxy.mjs"):
        include(entry)
    add("lib/server-features.json",read(BASE+"lib/server-features.json"))
    add("LICENSE",read("examples/LICENSE"))
    add("cogniva.mjs",(HERE/"cogniva.mjs").read_text(encoding="utf-8"))
    meta=json.loads(read(BASE+".codex-plugin/plugin.json"))
    meta.pop("skills")
    meta["interface"]={k:meta["interface"][k] for k in ("displayName","shortDescription")}
    add(".codex-plugin/plugin.json",meta)
    hooks=json.loads(read(BASE+"hosts/codex/hooks.json"))["hooks"]
    del hooks["PostToolUse"]
    hooks["Stop"]=hooks["Stop"][:1]
    for stages in hooks.values():
        for stage in stages:
            for hook in stage["hooks"]:
                hook["command"]=hook["command"].replace("scripts/hook.mjs","cogniva.mjs")
    add("hosts/codex/hooks.json",{"hooks":hooks})
    add("hosts/codex/.mcp.json",{"mcpServers":{"openviking-memory":{
        "command":"node","args":["cogniva.mjs","mcp"],"cwd":".","startup_timeout_sec":30}}})
    files[".agents/plugins/marketplace.json"]=json.dumps({"name":"cogniva","plugins":[{
        "name":meta["name"],"source":{"source":"local","path":"./plugin"},
        "policy":{"installation":"AVAILABLE","authentication":"ON_INSTALL"},"category":"Productivity"}]})
    return {"version":meta["version"],"files":files}

if __name__=="__main__":
    payload=package(sys.argv[1])
    (HERE/"openviking.json").write_text(json.dumps(payload,indent=1,ensure_ascii=False,sort_keys=True)+"\n",encoding="utf-8",newline="\n")
