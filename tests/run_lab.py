"""Run off-line tests in new, short-lived local Compose projects.

Requires the pinned images, Python wheels and local BGE file. Never starts an
installed instance. Native servers run normally, model and channel responses
come only from tests/lab.py. No host ports or external networks are permitted.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import secrets
import subprocess

ROOT=Path(__file__).resolve().parents[1]

def run(*args,stdin=None,capture=False):
    env={k:v for k,v in os.environ.items() if not k.startswith(("COGNIVA_","COMPOSE_"))}
    env.update(COMPOSE_DISABLE_ENV_FILE="1",COMPOSE_PROGRESS="quiet")
    result=subprocess.run(args,cwd=ROOT,env=env,check=True,text=True,encoding="utf-8",
                          input=stdin,stdout=subprocess.PIPE if capture else None)
    return result.stdout if capture else None

def check():
    context=run("docker","context","inspect","--format","{{.Endpoints.docker.Host}}",capture=True).strip()
    if not context.startswith(("unix:///","npipe:////./pipe/")) or os.environ.get("DOCKER_HOST"):
        raise SystemExit("Choose a local Docker context without a host override.")
    model=ROOT/".local/models/bge-small-zh-v1.5-f16.gguf"
    pinned=json.loads((ROOT/"ops/index-model.json").read_bytes())
    if not model.is_file() or model.resolve()!=model:
        raise SystemExit("Prepare the local BGE file before running the lab.")
    with model.open("rb") as stream:
        if hashlib.file_digest(stream,"sha256").hexdigest()!=pinned["sha256"]:
            raise SystemExit("Unexpected embedding model.")
    for name,_,expected in json.loads((ROOT/"wheels.json").read_bytes()):
        wheel=ROOT/name
        if not wheel.is_file() or wheel.resolve()!=wheel or not wheel.is_relative_to(ROOT):
            raise SystemExit("Prepare the pinned wheel: "+name)
        with wheel.open("rb") as stream:
            if hashlib.file_digest(stream,"sha256").hexdigest()!=expected:
                raise SystemExit("Unexpected wheel: "+name)

def suite(group):
    name="cognivalab"+secrets.token_hex(7)
    def dc(*args,**kw):
        return run("docker","compose","-p",name,"-f","compose.yaml","-f","tests/lab.yml",
                   "-f","tests/team_lab.yml",*args,**kw)
    def empty():
        for kind in ("container","network","volume"):
            opts=("-a",) if kind=="container" else ()
            if run("docker",kind,"ls",*opts,"-q","--filter","label=com.docker.compose.project="+name,capture=True).strip():
                raise RuntimeError("Found lab resources: "+name+" "+kind)
    empty()
    spec=json.loads(dc("--profile","setup","config","--format","json",capture=True))
    if spec["name"]!=name or not all(n.get("internal") for n in spec["networks"].values()):
        raise SystemExit("Lab requires isolated networks.")
    for resource in (*spec["volumes"].values(),*spec["networks"].values()):
        if resource.get("external") or not resource.get("name","").startswith(name+"_"):
            raise SystemExit("Refusing an external resource.")
    for service in spec["services"].values():
        if service.get("ports") or service.get("network_mode") or service.get("container_name"):
            raise SystemExit("Unexpected published or shared service.")
        if any(m["type"]=="bind" and not m.get("read_only") for m in service.get("volumes",())):
            raise SystemExit("Only read-only file mounts are allowed.")
    for image in sorted({s["image"] for s in spec["services"].values()}):
        run("docker","image","inspect","--format","{{.Id}}",image,capture=True)
    print("Running",group,"in",name,flush=True)
    password=secrets.token_urlsafe(24)+"\n"
    setup=("run","--rm","--pull","never","--no-deps","-T","prepare")
    web=("exec","-T","web","python","-Bu")
    try:
        dc(*setup,stdin=password)
        dc("up","-d","--pull","never","--no-build","lab","indexer","openviking","openbao","paperclip","web","assistant")
        dc(*setup,"python","-B","ops/prepare.py","bootstrap")
        dc("up","-d","--pull","never","--no-build","archive-import")
        if group=="team":
            dc(*web,"/audit/team_lab.py")
        else:
            dc(*web,"/audit/knowledge_lab.py")
            dc(*web,"/audit/schedule_lab.py",stdin=password)
            dc(*web,"/audit/portal_lab.py")
            dc(*web,"/audit/continuity_lab.py")
            dc(*web,"/audit/native_chat_lab.py")
            dc(*web,"/audit/archive_lab.py")
    finally:
        dc("--profile","setup","down","--volumes")
        empty()
        print("Disposed",name,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group",nargs="?",choices=("team","workspace","all"),default="all")
    group=parser.parse_args().group
    check()
    for current in (("team","workspace") if group=="all" else (group,)):
        suite(current)
