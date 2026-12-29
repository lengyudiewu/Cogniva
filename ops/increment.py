"""Build a private, directly runnable code-only delta. No release or data migration."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from urllib.parse import urlsplit

# These are bind-mounted program files. Database migrations and new dependencies
# need a reviewed release. Never archive the whole installation or .local.
WEB = {"ops/retention.py","ops/resources.py","ops/workspace_status.py","studio.py","app.py","ops/cloud.py","ops/team.py","ops/viking.py","ops/knowledge.py","ops/autolearn.py","ops/vector_api.py","ops/portal.py","ops/plans.py","ops/parcels.py","ops/migration.py","ops/migration_local.py","ops/migration_resources.py","ops/migration_ov.py","ops/migration_safe.py","ops/delivery.py","ops/synthesis.py","ops/archive.py","ops/cabinet.py","ops/desktop.py","ops/codex_memory.py","ops/public_site.py","ops/i18n.py"}
ENGINE = {"ops/engine.py","ops/plan_fire.py","ops/plan_native.py","ops/hermes_models.py","ops/codex_tools.py","ops/weixin_send.py"}
SHARED = {"ops/locker.py","ops/meter.py","ops/hermes_control.py"}
STATIC = {"ops/install_view.py","desktop/cogniva-codex.exe","install.py","ops/download.py","ops/index-model.json"}
FIXED = ("compose.yaml","edge.yaml","Caddyfile","wheels.json","ops/bao.hcl","ops/site.mjs","ops/https_setup.py",
         "ops/prepare.py","ops/prepare_safe.py","ops/tls_import.py","ops/vector_worker.py","ops/board.py","ops/team_setup.py","ops/knowledge_setup.py","ops/ingest.py","paperclip/package.json","paperclip/package-lock.json",
         "paperclip/Dockerfile")

def targets(name):
    if name in WEB or re.fullmatch(r"web/locales/[a-z]{2,3}(?:-[A-Za-z0-9]+)*\.json",name):
        return {"web"}
    if name in ENGINE:
        return {"assistant"}
    if name=="ops/locker.py":
        return {"web","assistant","archive-import"}
    if name in SHARED:
        return {"web","assistant"}
    if name in STATIC or re.fullmatch(r"web/[\w-]+\.(js|css|html|png|svg|ico|webp|woff2)",name):
        return set()
    raise ValueError("增量包不支持此路径 "+name)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def contents(root, name):
    p=root/name
    if p.resolve()!=p or p.is_symlink():
        raise ValueError("路径存在链接 "+name)
    return p.read_bytes() if p.is_file() else None

def fingerprint(root,name):
    data=contents(root,name)
    return None if data is None else sha(data)

def files(root):
    result=WEB|ENGINE|SHARED|STATIC
    for folder in ["web","web/locales"]:
        for p in (root/folder).iterdir():
            if p.is_file() and not p.name.startswith("."):
                name=p.relative_to(root).as_posix()
                targets(name)
                result.add(name)
    return result

def build(old,new,out):
    old,new=old.resolve(),new.resolve()
    fixed=set(FIXED)
    python_sources=set()
    for base in (old,new):
        if not (base/"app.py").is_file():raise ValueError("无效的源码目录")
        fixed.update(p.relative_to(base).as_posix() for p in (base/"ops/plugins").rglob("*") if p.is_file())
        fixed.update(p.relative_to(base).as_posix() for folder in ("ops","ops/wheels") for p in (base/folder).glob("*.whl"))
        python_sources.update(p.relative_to(base).as_posix() for p in (base/"ops").rglob("*.py") if p.is_file())
    candidates=files(old)|files(new)
    # The generator itself runs on the build machine. Guard unassigned modules at build time.
    guarded=fixed|(python_sources-candidates-{"ops/increment.py"})
    changed=[n for n in sorted(guarded) if fingerprint(old,n)!=fingerprint(new,n)]
    if changed:
        raise ValueError("以下组件需走正式升级，未生成增量包 "+", ".join(changed))
    payload={}
    diff={}
    for name in sorted(candidates):
        before=fingerprint(old,name)
        data=contents(new,name)
        if data is None:
            if before:raise ValueError("不能通过日常更新删除文件 "+name)
            continue
        if sha(data)==before:continue
        if name.endswith(".py"):compile(data,name,"exec")
        if name.endswith(".json"):json.loads(data)
        payload[name]=data
        diff[name]=[before,sha(data)]
    if not diff:raise ValueError("没有需要部署的程序变更")
    manifest={"files":diff,"base":{n:fingerprint(old,n) for n in sorted(fixed)}}
    with zipfile.ZipFile(out,"x",compression=zipfile.ZIP_DEFLATED) as z:
        z.write(Path(__file__),"__main__.py")
        z.writestr("manifest.json",json.dumps(manifest,sort_keys=True))
        for name,data in payload.items():z.writestr("code/"+name,data)
    print("SHA-256",sha(out.read_bytes()))
    print("变更文件",", ".join(diff))

def docker(root):
    if (root/".access-ports").exists():raise ValueError("访问端口尚未确认，请先完成安装")
    saved=json.loads((root/".local/instance.json").read_text("utf8"))
    project=saved["project"]
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}",project):raise ValueError("实例名无效")
    if os.getenv("DOCKER_CONTEXT") or os.getenv("DOCKER_HOST"):raise ValueError("仅支持本机 Docker")
    for key in ("COMPOSE_FILE","COMPOSE_PROFILES","COGNIVA_SITE","COGNIVA_PAPERCLIP_ORIGIN"):
        os.environ.pop(key,None)
    origin=saved["origin"]
    os.environ.update(COMPOSE_PROJECT_NAME=project,COMPOSE_DISABLE_ENV_FILE="1",
                      COGNIVA_PORT=str(saved["port"]),COGNIVA_ORIGIN=origin,
                      COGNIVA_HTTP_PORT=str(saved.get("httpPort",80)),
                      COGNIVA_HTTPS_PORT=str(saved.get("httpsPort",urlsplit(origin).port or 443)),
                      COGNIVA_PAPERCLIP_ORIGIN=origin,COGNIVA_SITE="1" if origin and (root/".release").is_file() else "0")
    def inspect(*args):
        return subprocess.check_output(["docker",*args],cwd=root,encoding="utf8",timeout=30).strip()
    if not inspect("context","inspect","--format","{{(index .Endpoints \"docker\").Host}}").startswith(("unix:///","npipe:////./pipe/")):
        raise ValueError("只允许本机实例")
    paths=inspect("ps","-a","--filter","label=com.docker.compose.project="+project,
                  "--format",'{{.Label "com.docker.compose.project.working_dir"}}')
    if not paths or any(Path(line).resolve()!=root for line in paths.splitlines()):
        raise ValueError("实例目录与当前安装不一致")
    def reload(services):
        if services:
            subprocess.run(["docker","compose","-p",project,"-f","compose.yaml","up","-d","--no-deps",
                            "--pull","never","--force-recreate",*sorted(services)],check=True,cwd=root,timeout=120)
        deadline=time.monotonic()+45
        while True:
            health=subprocess.run([sys.executable,"-IB","install.py","status"],cwd=root,
                                  stdout=subprocess.DEVNULL,timeout=40)
            if health.returncode==0:
                if "archive-import" in services and subprocess.run(
                        ["docker","compose","-p",project,"-f","compose.yaml","exec","-T","archive-import",
                         "/app/.venv/bin/python","-IB","/bundle/ingest.py","health"],
                        cwd=root,timeout=10).returncode:
                    if time.monotonic()>=deadline:raise RuntimeError("资料导入服务未能正常启动")
                    time.sleep(2)
                    continue
                if "assistant" not in services:return
                if subprocess.run(["docker","compose","-p",project,"-f","compose.yaml","exec","-T",
                                   "assistant","/opt/hermes/.venv/bin/python","-B","-c","import sys;sys.path.insert(0,'/bundle');import engine"],
                                  cwd=root,timeout=10).returncode:
                    if time.monotonic()>=deadline:raise RuntimeError("助手未能正常启动")
                    time.sleep(2)
                    continue
                code=("import app,studio,sys\nwith app.connect() as db: cfg=studio.config(db)\n"
                      "ok=studio.passed(cfg) if cfg.get('model') else "
                      "(not cfg.get('active') or studio.report(cfg).get('installed'));"
                      "sys.exit(0 if ok else 1)")
                if subprocess.run(["docker","compose","-p",project,"-f","compose.yaml","exec","-T","web",
                                   "python","-c",code],cwd=root,timeout=10).returncode==0:return
            if time.monotonic()>=deadline:raise RuntimeError("更新后服务检查未通过")
            time.sleep(2)
    return reload

def replace(path,data):
    staging=tempfile.NamedTemporaryFile(dir=path.parent,prefix=".cogniva-",delete=False)
    tmp=Path(staging.name)
    try:
        with staging:
            staging.write(data)
            staging.flush()
            os.fsync(staging.fileno())
        tmp.chmod(0o644)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def apply(root,archive,mode,connect=docker):
    root=root.resolve()
    with zipfile.ZipFile(archive) as z:
        manifest=json.loads(z.read("manifest.json"))
        diff=manifest["files"]
        for n,v in manifest["base"].items():
            if not (n in FIXED or re.fullmatch(r"ops/(?:(?:wheels/)?[\w.-]+\.whl|plugins/(?:@?[\w-]+/)*[\w-]+(?:\.(?:py|json|md|ya?ml|toml|mjs|js))?)",n)) or fingerprint(root,n)!=v:raise ValueError("环境版本不一致 "+n)
        services=set()
        new={}
        for name,(before,after) in diff.items():
            services.update(targets(name))
            new[name]=z.read("code/"+name)
            if sha(new[name])!=after:raise ValueError("变更文件校验失败 "+name)
    # Older installations cache assets indefinitely. Refresh once there.
    if any(p.startswith(("web/","desktop/")) for p in diff) and b"@lru_cache(maxsize=12)" in contents(root,"app.py"):
        services.add("web")
    ident=sha(json.dumps(manifest,sort_keys=True).encode())
    backup=root/".local"/"updates"/ident
    if backup.resolve()!=backup:raise ValueError("备份路径异常")
    pending=backup/".reload-pending"
    if pending.resolve()!=pending or (pending.exists() and not pending.is_file()):
        raise ValueError("更新回执路径异常")
    resuming=pending.is_file()
    reverse=mode=="rollback"
    plan={}
    original={}
    for name,pair in diff.items():
        data=contents(root,name)
        actual=None if data is None else sha(data)
        if actual==pair[0 if reverse else 1]:continue
        if actual!=pair[1 if reverse else 0]:raise ValueError("现有文件与预期不符，未覆盖 "+name)
        original[name]=data
        if reverse:
            b=contents(backup,name)
            if (sha(b) if b is not None else None)!=pair[0]:raise ValueError("原件校验失败 "+name)
            plan[name]=b
        else:plan[name]=new[name]
    if not plan and not resuming:services.clear()
    print("需要重建的服务",", ".join(sorted(services)) or "无")
    print("待变更文件",", ".join(plan) or "无")
    if mode=="plan" or not (plan or resuming):return
    reload=connect(root)
    if not plan:
        reload(services)
        pending.unlink()
        print("服务检查通过")
        return
    if not resuming:reload(set())
    if not reverse:
        for name,data in original.items():
            if data is None:continue
            dest=backup/name
            if dest.resolve()!=dest:raise ValueError("备份路径异常")
            dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            if not dest.exists():replace(dest,data)
            if contents(backup,name)!=data:raise ValueError("备份校验失败 "+name)
    if services and not resuming:
        # A file hash can confirm replacement, but the last restart may not
        # have happened. Keep the marker until services have been checked.
        backup.mkdir(parents=True,exist_ok=True,mode=0o700)
        pending.touch(exist_ok=True)
    moved=[]
    try:
        for name,data in plan.items():
            if contents(root,name)!=original[name]:raise ValueError("文件发生变化 "+name)
            if data is None:(root/name).unlink()
            else:replace(root/name,data)
            moved.append(name)
        reload(services)
    except (Exception, KeyboardInterrupt):
        for name in reversed(moved):
            if original[name] is None:(root/name).unlink()
            else:replace(root/name,original[name])
        if moved:
            print("变更未通过，已恢复程序文件，重新检查服务")
            reload(services)
        if not resuming:pending.unlink(missing_ok=True)
        raise
    pending.unlink(missing_ok=True)
    print("服务检查通过")

def main():
    parser=argparse.ArgumentParser()
    if sys.argv[0].endswith(".pyz"):
        parser.add_argument("mode",choices=["plan","apply","rollback"])
        parser.add_argument("root",type=Path)
        args=parser.parse_args()
        lock=args.root.resolve()/".local"/"update.lock"
        if lock.resolve()!=lock:raise ValueError("更新锁路径异常")
        with lock.open("a+b") as f:
            if sys.platform=="win32":
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            apply(args.root,Path(sys.argv[0]),args.mode)
    else:
        for name in ["old","new","out"]:parser.add_argument(name,type=Path)
        args=parser.parse_args()
        if args.out.suffix!=".pyz":raise ValueError("文件名应以 .pyz 结尾")
        build(args.old,args.new,args.out)

if __name__=="__main__":
    main()
