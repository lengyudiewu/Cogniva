"""Run with Python 3.10+ and local Docker Compose v2."""
import argparse
import getpass
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
start = time.monotonic()

def progress(detail,pct):
    path=os.getenv("COGNIVA_PROGRESS")
    if path:
        Path(path).write_text(f"{pct}|{detail}\n",encoding="utf8")

def log(msg):
    print(f"[{time.monotonic()-start:5.1f}s] {msg}", flush=True)

def run(*args, stdin="", capture=False, optional=False):
    process = subprocess.run(args, cwd=ROOT, input=stdin, text=True, encoding="utf-8", errors="replace",
                             stdout=subprocess.PIPE if capture else None,
                             stderr=subprocess.PIPE if capture else None)
    if process.returncode and not optional:
        raise RuntimeError(f"命令未完成（退出码 {process.returncode}），请检查上一步提示。")
    return process.stdout if process.returncode==0 else None

def dc(*args,**kwargs):
    return run("docker","compose","-p",project,"-f","compose.yaml",*args,**kwargs)

def private_dir(folder):
    if folder.is_symlink():
        raise RuntimeError("请使用独立的本地安装目录。")
    if not folder.exists():
        folder.mkdir(mode=0o700)
    if os.name=="nt":
        sid=run("whoami","/user","/fo","csv","/nh",capture=True).strip().split(",")[-1].strip('"')
        run("icacls",str(folder),"/inheritance:r","/grant:r",f"*{sid}:(OI)(CI)F",capture=True)
    else:
        folder.chmod(0o700)

def model():
    # The official OpenViking image loads this model by default on its first index.
    folder=ROOT/".local"/"models"
    private_dir(folder.parent)
    private_dir(folder)
    target=folder/"bge-small-zh-v1.5-f16.gguf"
    expected="ab9b81d9cd329c712eee379cf0068eabe6a5e2a01d0def61535eba9384085e2c"
    def matches(path):
        h=hashlib.sha256()
        with path.open("rb") as f:
            for part in iter(lambda:f.read(1024*1024),b""):
                h.update(part)
        return h.hexdigest()==expected
    if target.exists():
        if matches(target):
            log("本地索引模型已校验")
            return
        raise RuntimeError("已有索引模型校验失败，请检查 .local/models 中的文件。")
    partial=target.with_suffix(".part")
    bundled=ROOT/"offline"/target.name
    if bundled.is_file():
        if not matches(bundled):
            raise RuntimeError("内置索引模型校验未通过。")
        shutil.copyfile(bundled,partial)
        partial.replace(target)
        log("已载入内置索引模型")
        return
    url=("https://huggingface.co/CompendiumLabs/bge-small-zh-v1.5-gguf/resolve/"
         "5bf683e6a1bd454bbb60ba051088c50731d63fcb/"+target.name+"?download=true")
    log("获取 OpenViking 默认本地索引模型，约 48 MB")
    with urllib.request.urlopen(url,timeout=60) as resp,partial.open("wb") as out:
        while chunk:=resp.read(1024*1024):
            out.write(chunk)
            progress(f"OpenViking · {min(99,out.tell()*100//47886240)}%",45+min(14,out.tell()*15//47886240))
            if out.tell()%(10*1024*1024)==0:
                log(f"本地索引模型 {out.tell()*100//47886240}%")
    if not matches(partial):
        raise RuntimeError("索引模型校验失败，未启用。")
    partial.replace(target)
    log("本地索引模型 100%，已校验")

def credentials():
    # Only the initial installation writes this file. A retry never resets the account.
    folder=ROOT/".local"
    private_dir(folder)
    folder=folder/project
    private_dir(folder)
    password_file=folder/"首次登录.txt"
    if password_file.is_symlink():
        raise RuntimeError("登录文件不能指向其他文件。")
    if password_file.exists():
        lines=password_file.read_text(encoding="utf-8-sig").splitlines()
        if not lines or len(lines[-1])<12:
            raise RuntimeError("首次登录文件不完整，请检查安装目录。")
        return lines[-1],password_file
    exists=run("docker","volume","inspect",project+"_accounts",capture=True,optional=True)
    if exists and dc("run","--rm","--no-deps","-T","prepare","python","-c",
                     "from pathlib import Path;print(int(Path('/state/space.db').exists()))",
                     capture=True).strip()=="1":
        return "",None
    password=secrets.token_urlsafe(20)
    with password_file.open("x",encoding="utf-8-sig") as f:
        f.write(f"知衍 · 仅首次登录使用\n{origin or address}\n账号  admin\n请复制最后一行作为密码，改密后此文件失效。\n\n{password}\n")
        f.flush()
        os.fsync(f.fileno())
    return password,password_file

def check():
    result=dc("exec","-T","web","python","app.py","check",capture=True,optional=True)
    if not result:
        return {"web":False}
    data=json.loads(result)
    try:
        req=urllib.request.Request(address+"api/health",headers={"Host":urlsplit(origin or address).netloc})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=3) as r:
            data["web"]=data["web"] and json.load(r).get("status")=="ok"
    except (OSError,ValueError):
        data["web"]=False
    return data

def ready(wait):
    deadline=time.monotonic()+wait
    last=None
    while True:
        state=check()
        progress(f"检查 / Checks · {sum(bool(x) for x in state.values())}/5",80+min(15,3*sum(bool(x) for x in state.values())))
        if last!=state:
            log("　".join(f"{k} {'正常' if v else '未就绪'}" for k,v in state.items()))
            last=state
        if len(state)==5 and all(state.values()):
            return
        if time.monotonic()>=deadline:
            raise RuntimeError("基础服务尚未就绪。稍后运行 python3 install.py status 再检查。")
        time.sleep(2)

def paperclip_image(image):
    # This tag belongs to the local build. Never resolve it via a public registry.
    release=image.rsplit(":",1)[1]
    def version():
        return run("docker","image","inspect",image,"--format",
                   '{{index .Config.Labels "io.cogniva.paperclip.release"}}',
                   capture=True,optional=True)
    current=version()
    if current is None:
        archive=ROOT/"offline"/"paperclip.tar"
        if archive.exists():
            log("校验并载入内置 Paperclip")
            expected=archive.with_suffix(".sha256").read_text("ascii").strip()
            h=hashlib.sha256()
            with archive.open("rb") as f:
                for chunk in iter(lambda:f.read(4194304),b""):
                    h.update(chunk)
            if h.hexdigest()!=expected:
                raise RuntimeError("内置 Paperclip 镜像校验失败。")
            run("docker","load","-i",str(archive))
        else:
            log("从锁定版本的 npm 依赖构建 Paperclip")
            run("docker","build","-t",image,str(ROOT/"paperclip"))
        current=version()
    if not current or current.strip()!=release:
        raise RuntimeError("Paperclip 本地镜像与发行版本不符，请核对镜像标签。")

def login_info():
    print(f"登录地址 / URL       {origin or address}\n登录账号 / Account   admin",flush=True)
    path=ROOT/".local"/project/"首次登录.txt"
    if path.is_file() and not path.is_symlink():
        if not sys.stdout.isatty():
            print("请在本人终端查看首次登录信息 / Initial login file",path)
            return
        password=path.read_text(encoding="utf-8-sig").splitlines()[-1]
        if dc("exec","-T","web","python","app.py","verify-initial",
              stdin=password+"\n",capture=True).strip()=="initial":
            print("临时密码 / Password ",password)
            print("首次登录后请设置新密码。 / Set a new password on first sign-in.")
            return
    print("请使用已设置的密码。 / Use your existing password.")

def install():
    marker=ROOT/".local"/project/"installed"
    if marker.is_file():
        volumes=run("docker","volume","ls","--format","{{.Name}}",capture=True).splitlines()
        required=["accounts","bao","seal","recovery","archive","paper"]
        if marker.read_text().strip()=="2":
            required.extend(["link","hermes"])
        missing=[name for name in required if project+"_"+name not in volumes]
        if missing:
            raise RuntimeError("已有安装缺少数据卷，请先核对备份　"+", ".join(missing))
    log("2/6　核对基础镜像。已下载的版本会复用")
    images=sorted(set(dc("--profile","setup","config","--images",capture=True).splitlines()))
    for n,image in enumerate(images,1):
        component=image.split("@")[0].split(":")[0].split("/")[-1]
        progress(f"{component}  {n}/{len(images)}",(n-1)*45//len(images))
        log(image.split("@")[0])
        if image.startswith("cogniva/paperclip:"):
            paperclip_image(image)
            continue
        if run("docker","image","inspect",image,"--format","{{.Id}}",capture=True,optional=True) is None:
            cache=ROOT/"offline"/"hermes.tar"
            if "nousresearch/hermes-agent" in image and cache.is_file():
                log("从离线包载入 Hermes")
                with cache.open("rb") as f:
                    checksum=hashlib.sha256()
                    for block in iter(lambda:f.read(4194304),b""):
                        checksum.update(block)
                if checksum.hexdigest()!="8b4c0055e07095d6ce9c3be93df85678c2fc0acc7a071ef70113321cd1fac147":
                    raise RuntimeError("内置 Hermes 镜像校验失败。")
                run("docker","load","-i",str(cache))
                run("docker","image","inspect",image,"--format","{{.Id}}",capture=True)
            else:
                run("docker","pull",image)
    progress("OpenViking · 48 MB",45)
    model()
    progress("工作区 / Workspace",60)
    log("3/6　准备私人空间、数据库和首次登录文件")
    password,_=credentials()
    dc("run","--rm","--no-deps","-T","prepare",stdin=password+"\n")
    progress("OpenBao",68)
    log("4/6　启动凭证服务并检查解封状态")
    dc("up","-d","openbao")
    dc("run","--rm","--no-deps","-T","prepare","python","ops/prepare.py","vault")
    dc("run","--rm","--no-deps","-T","prepare","python","ops/locker.py")
    progress("启动 / Starting",75)
    log("5/6　启动成员协作、知识库和网页")
    dc("up","-d","indexer","paperclip","openviking","assistant","web")
    log("6/6　等待基础服务通过实际检查")
    ready(180)
    progress("Paperclip · 初始化 / Setup",97)
    log("初始化 Paperclip 工作空间及本地成员接口")
    dc("run","--rm","--no-deps","-T","prepare","python","ops/board.py")
    marker.write_text("2\n",encoding="ascii")
    if not instance.exists():
        with instance.open("x",encoding="utf8") as f:
            json.dump(dict(project=project,port=port,origin=origin),f)
    if not origin:
        login_info()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("command",nargs="?",default="install",choices=["install","status","stop","reset-password","login-info"])
    action=parser.parse_args().command
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}",project) or not port.isdigit() or not 1024<=int(port)<=65535:
        raise RuntimeError("实例名或端口无效。")
    if origin and (not origin.startswith("https://") or not urlsplit(origin).hostname or
                   urlsplit(origin).path or "@" in origin or "?" in origin or "#" in origin):
        raise RuntimeError("对外网址仅支持 HTTPS 域名和可选端口。")
    if action!="login-info":
        log("1/6　检查本机 Docker、Compose 和 Linux 容器环境" if action=="install" else "检查环境")
    if os.environ.get("DOCKER_CONTEXT"):
        raise RuntimeError("请在目标服务器本机运行，取消 DOCKER_CONTEXT 后重试。")
    endpoint=os.environ.get("DOCKER_HOST") or run("docker","context","inspect","--format",
        '{{(index .Endpoints "docker").Host}}',capture=True).strip()
    if not endpoint.startswith(("unix:///","npipe:////./pipe/")):
        raise RuntimeError("本安装器仅操作本机 Docker。")
    if action=="login-info":
        return login_info()
    if run("docker","info","--format","{{.OSType}}",capture=True).strip()!="linux":
        raise RuntimeError("需要 Docker Linux 容器。")
    run("docker","compose","version")
    dc("--profile","setup","config","-q")
    # Refuse an unrelated stack even when it happens to use the same project name.
    paths=run("docker","ps","-a","--filter","label=com.docker.compose.project="+project,
              "--format",'{{.Label "com.docker.compose.project.working_dir"}}',capture=True)
    for path in paths.splitlines():
        if path.strip() and Path(path.strip()).resolve()!=ROOT:
            raise RuntimeError("已有同名实例在其他目录，请回原目录运行。")
    if action=="install":
        install()
    elif action=="status":
        ready(0)
    elif action=="stop":
        dc("stop","assistant","web","paperclip","openviking","indexer","openbao")
    else:
        if not sys.stdin.isatty():
            raise RuntimeError("请在本机交互终端设置新密码。")
        password=getpass.getpass("新密码（12 至 256 个字符）　")
        if password.strip()!=password or not 12<=len(password)<=256 or password!=getpass.getpass("再输入一次　"):
            raise RuntimeError("请检查长度、首尾空格以及两次输入是否一致。")
        dc("exec","-T","web","python","app.py","reset",stdin=password+"\n")
        log("密码已更换，原会话已退出。")

if __name__=="__main__":
    os.umask(0o077)
    os.environ["COMPOSE_DISABLE_ENV_FILE"]="1"
    instance=ROOT/".local"/"instance.json"
    try:
        saved=json.loads(instance.read_text(encoding="utf8")) if instance.exists() else {}
        project=os.environ.get("COMPOSE_PROJECT_NAME",saved.get("project","cogniva"))
        port=os.environ.get("COGNIVA_PORT",saved.get("port","18231"))
        origin=os.environ.get("COGNIVA_ORIGIN",saved.get("origin","")).rstrip("/")
        address=f"http://127.0.0.1:{port}/"
        os.environ.update(COGNIVA_PORT=port,COGNIVA_ORIGIN=origin)
        if origin:
            os.environ.setdefault("COGNIVA_PAPERCLIP_ORIGIN",origin)
            if (ROOT/".release").is_file():os.environ["COGNIVA_SITE"]="1"
        main()
    except (OSError,RuntimeError,ValueError,KeyboardInterrupt) as exc:
        log("已停止。"+str(exc))
        if len(sys.argv)==1 or sys.argv[1]=="install":
            log("解决上方问题后，在此目录重跑安装命令即可继续。")
        sys.exit(1)
