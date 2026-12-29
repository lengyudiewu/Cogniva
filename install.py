"""Run with Python 3.10+ and local Docker Compose v2."""
import argparse
import concurrent.futures
import threading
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
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from ops import download

start = time.monotonic()

def language():
    lang=os.getenv("COGNIVA_LANG") or os.getenv("LC_ALL") or os.getenv("LANG","")
    return "en" if lang=="en" or lang.startswith("en_") else "zh"

def label(zh,en):
    return en if language()=="en" else zh

def progress(step,note="",rows=(),**details):
    path=os.getenv("COGNIVA_PROGRESS")
    if path:
        tmp=Path(path+".next")
        tmp.write_text(json.dumps(dict(step=step,note=note,rows=list(rows),**details),ensure_ascii=False)+"\n",encoding="utf8")
        tmp.replace(path)

def service(name):
    return {"web":label("工作台","Web"),"database":label("数据库","Database"),
            "openbao":"OpenBao","openviking":"OpenViking","paperclip":"Paperclip",
            "assistant":"Hermes","indexer":"llama.cpp"}.get(name,name)

def verification(status):
    start=None
    def report(done,total):
        nonlocal start
        if not total or done>total:return
        now=time.monotonic()
        if start is None:start=now
        metrics=dict(pct=done*100//total)
        if 0<done<total and now>start:metrics["speed"]=done/(now-start)
        status("verifying",f"{done/1048576:.1f} / {total/1048576:.1f} MiB",**metrics)
    return report

def fetch(url,target,meta,workers,update,status):
    def retry(message):
        log(message)
        status("retrying")
    download.fetch(url,target,meta,workers,update,notify=retry,verify=verification(status))

def log(msg):
    print(f"[{time.monotonic()-start:5.1f}s] {msg}", flush=True)

def run(*args, stdin="", capture=False, optional=False):
    process = subprocess.run(args, cwd=ROOT, input=stdin, text=True, encoding="utf-8", errors="replace",
                             stdout=subprocess.PIPE if capture else None,
                             stderr=subprocess.PIPE if capture else None)
    if process.returncode and optional and "--output" in args and "build" in args:
        # Only retry using the standard exporter for an incompatible exporter.
        # Do not repeat dependency downloads after network or installation errors.
        detail=(process.stderr or "")[-3500:]
        print(detail, file=sys.stderr, flush=True)
        if not re.search(r"zstd|compression|exporter|unknown flag: --output",detail,re.I):
            raise RuntimeError("Paperclip 构建失败，请检查构建日志")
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

def model(update=lambda *args:None, workers=4, status=lambda *args,**kwargs:None):
    # The official OpenViking image loads this model by default on its first index.
    folder=ROOT/".local"/"models"
    if not folder.parent.exists() or folder.parent.is_symlink():private_dir(folder.parent)
    private_dir(folder)
    target=folder/"bge-small-zh-v1.5-f16.gguf"
    expected="ab9b81d9cd329c712eee379cf0068eabe6a5e2a01d0def61535eba9384085e2c"
    def matches(path):
        return download.digest(path,verification(status))==expected
    if target.is_symlink() or target.with_suffix(".part").is_symlink():raise RuntimeError("模型路径异常")
    if target.exists():
        status("verifying")
        if matches(target):
            log("本地索引模型已校验")
            return "cached"
        raise RuntimeError("已有索引模型校验失败，请检查 .local/models 中的文件。")
    partial=target.with_suffix(".part")
    bundled=ROOT/"offline"/target.name
    if bundled.is_file():
        status("verifying")
        if not matches(bundled):
            raise RuntimeError("内置索引模型校验未通过。")
        shutil.copyfile(bundled,partial)
        partial.replace(target)
        log("已载入内置索引模型")
        return
    url=("https://huggingface.co/CompendiumLabs/bge-small-zh-v1.5-gguf/resolve/"
         "5bf683e6a1bd454bbb60ba051088c50731d63fcb/"+target.name+"?download=true")
    log("获取 OpenViking 默认本地索引模型，约 48 MB")
    meta=json.loads((ROOT/"ops/index-model.json").read_text("utf8"))
    if meta["sha256"] != expected:
        raise RuntimeError("索引模型清单不匹配")
    fetch(url,target,meta,workers,update,status)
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

def current_address():
    if not (ROOT/".release").is_file():
        return origin or address
    value=dc("exec","-T","web","python","-IB","/app/ops/public_site.py","origin",capture=True).strip()
    parsed=urlsplit(value)
    if (parsed.scheme not in ("http","https") or not parsed.hostname or parsed.netloc!=value.split("//",1)[-1]
            or "@" in value or not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]{1,5})?",parsed.netloc)):
        raise RuntimeError("无法确认当前登录地址 / Cannot determine the active site URL.")
    return value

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

def ready(wait,initialize_board=False):
    deadline=time.monotonic()+wait
    last=None
    names=("database","web","openbao","openviking","paperclip")
    while True:
        state=check()
        rows=[dict(name=service(k),state="ready" if state.get(k) else "verifying")
              for k in names]
        if initialize_board and state.get("paperclip"):rows[-1]["state"]="awaiting_init"
        progress(8,rows=rows)
        if last!=state:
            log("　".join(f"{k} {'正常' if v else '未就绪'}" for k,v in state.items()))
            last=state
        if all(state.get(k) for k in names):
            if initialize_board:
                rows[-1]["state"]="verifying"
                progress(8,label("正在初始化 Paperclip","Initializing Paperclip"),rows)
                try:dc("run","--rm","--no-deps","-T","prepare","python","ops/board.py")
                except Exception:
                    rows[-1]["state"]="failed"
                    progress(8,label("Paperclip 初始化失败","Paperclip initialization failed"),rows)
                    raise
                rows[-1]["state"]="ready"
                progress(8,rows=rows)
            return
        if time.monotonic()>=deadline:
            for row in rows:
                if row["state"]=="verifying":row["state"]="failed"
            progress(8,label("部分服务尚未就绪","Some services are unavailable"),rows)
            raise RuntimeError("基础服务尚未就绪。稍后运行 python3 install.py status 再检查。")
        time.sleep(.6)

def paperclip_image(image, update=lambda *args:None, workers=4, status=lambda *args,**kwargs:None):
    # This tag belongs to the local build. Never resolve it via a public registry.
    release=image.rsplit(":",1)[1]
    def version():
        return run("docker","image","inspect",image,"--format",
                   '{{index .Config.Labels "io.cogniva.paperclip.release"}}',
                   capture=True,optional=True)
    current=version()
    cached=current is not None
    if current is None:
        archive=ROOT/"offline"/"paperclip.tar"
        prebuilt=ROOT/"paperclip/prebuilt.json"
        if not archive.exists() and prebuilt.is_file():
            meta=json.loads(prebuilt.read_text("utf8"))
            if meta["release"]!=release or not re.fullmatch(r"v[0-9]+(?:[.-][0-9a-z]+)+", meta["tag"]) or not re.fullmatch(r"[0-9a-f]{64}", meta["sha256"]):
                raise RuntimeError("Paperclip 发行清单不匹配")
            cache=ROOT/".local"/"images"
            if not cache.parent.exists() or cache.parent.is_symlink():private_dir(cache.parent)
            private_dir(cache)
            package=cache/(meta["sha256"]+".tar.gz")
            if package.is_symlink():
                raise RuntimeError("镜像缓存路径异常")
            offline=ROOT/"offline"/"paperclip-linux-amd64.tar.gz"
            if offline.is_file():
                package=offline
            if not package.exists():
                url="https://github.com/lengyudiewu/Cogniva/releases/download/"+meta["tag"]+"/paperclip-linux-amd64.tar.gz"
                fetch(url,package,meta,workers,update,status)
            else:
                status("verifying")
                if download.digest(package,verification(status))!=meta["sha256"]:
                    raise RuntimeError("镜像校验失败，请检查缓存或离线包")
            status("extracting")
            run("docker","load","-i",str(package))
        elif archive.exists():
            status("verifying")
            log("校验并载入内置 Paperclip")
            expected=archive.with_suffix(".sha256").read_text("ascii").strip()
            if download.digest(archive,verification(status))!=expected:
                raise RuntimeError("内置 Paperclip 镜像校验失败。")
            status("extracting")
            run("docker","load","-i",str(archive))
        else:
            log("从锁定版本的 npm 依赖构建 Paperclip")
            status("building")
            build=("docker","build","-t",image)
            context=str(ROOT/"paperclip")
            output=run(*build,"--output","type=image,compression=zstd,compression-level=1",context,
                       capture=True,optional=True)
            if output is None or not version():
                log("快速构建未生成本机镜像，复用缓存并使用默认导出")
                run(*build,context)
        current=version()
    if not current or current.strip()!=release:
        raise RuntimeError("Paperclip 本地镜像与发行版本不符，请核对镜像标签。")

    return "cached" if cached else "done"

def login_info():
    from ops import install_view
    current=current_address()
    elapsed=os.getenv("COGNIVA_ELAPSED","")
    reason=""
    retry=os.getenv("COGNIVA_RETRY_UTC","")
    confirmed=os.getenv("COGNIVA_CONFIRMED_URL")
    if confirmed:
        if confirmed!=current:raise RuntimeError("访问地址已改变，请重新核验。 / Site URL changed. Verify again.")
        remember_instance(current)
    if current.startswith("http://") and (ROOT/".release").is_file():
        reason=os.getenv("COGNIVA_REASON") or "http"
        if reason=="http" and instance.is_file() and saved.get("retryOrigin")==current:
            retry=saved.get("retryUTC","")
    path=ROOT/".local"/project/"首次登录.txt"
    password=""
    redirected=False
    if path.is_file() and not path.is_symlink():
        if sys.stdout.isatty():
            candidate=path.read_text(encoding="utf-8-sig").splitlines()[-1]
            if dc("exec","-T","web","python","app.py","verify-initial",
                  stdin=candidate+"\n",capture=True).strip()=="initial":
                password=candidate
        else:
            redirected=True
    duration=int(elapsed) if elapsed.isdecimal() else None
    lines=install_view.finish(duration,current,"admin",password,reason,language(),retry)
    if redirected:
        lines.append(label("请在本人终端查看首次登录信息。","View initial sign-in details in your terminal."))
    elif not password:
        lines.append(label("请使用已设置的密码。","Use your existing password."))
    print("\n".join(lines),flush=True)

def pull_image(image,status):
    layers=set()
    done=set()
    with subprocess.Popen(["docker","pull",image],cwd=ROOT,stdout=subprocess.PIPE,
                          text=True,encoding="utf8",errors="replace") as child:
        for line in child.stdout:
            print(line.rstrip(), flush=True)
            name,_,stage=line.strip().partition(": ")
            if not re.fullmatch("[0-9a-f]{8,64}",name):continue
            layers.add(name)
            if stage in ("Pull complete","Already exists"):done.add(name)
            state="downloading"
            if stage.startswith("Retrying"):state="retrying"
            elif stage.startswith("Extracting"):state="extracting"
            elif stage.startswith("Verifying"):state="verifying"
            # A layer byte counter describes one stream, never the whole image.
            amount=re.search(r"([0-9.]+[kMGT]?B)\s*/\s*([0-9.]+[kMGT]?B)",stage)
            detail="/".join(amount.groups()) if amount else ""
            status(state,detail,layers=[len(done),len(layers)])
        if child.wait():
            raise RuntimeError("镜像下载未完成 "+image.split("@")[0])

def image_asset(image,update,status,workers):
    if image.startswith("cogniva/paperclip:"):
        return paperclip_image(image,update,workers,status)
    if run("docker","image","inspect",image,"--format","{{.Id}}",capture=True,optional=True) is None:
        cache=ROOT/"offline"/"hermes.tar"
        if "nousresearch/hermes-agent" in image and cache.is_file():
            status("verifying")
            log("从离线包载入 Hermes")
            if download.digest(cache,verification(status))!="8b4c0055e07095d6ce9c3be93df85678c2fc0acc7a071ef70113321cd1fac147":
                raise RuntimeError("内置 Hermes 镜像校验失败。")
            status("extracting")
            run("docker","load","-i",str(cache))
            run("docker","image","inspect",image,"--format","{{.Id}}",capture=True)
        else:
            pull_image(image, status)
    else:
        return "cached"

def limits():
    cores=os.cpu_count() or 1
    try:
        ram=os.sysconf("SC_PAGE_SIZE")*os.sysconf("SC_PHYS_PAGES")
    except (ValueError,AttributeError,OSError):
        ram=8<<30
    return (2,4) if cores<2 else (3,6) if ram<3<<30 else (4,6)

class Downloads:
    def __init__(self,images):
        self.lock=threading.Lock()
        self.assets={}
        for image in [*images,None]:
            key=image.split("@")[0].split("/")[-1].split(":")[0] if image else "BGE"
            name={"python":"Python","hermes-agent":"Hermes","caddy":"Caddy"}.get(key,service(key))
            self.assets[image]=dict(name=name,state="waiting")
        self.services={}
        self.note=""
        self.emit()

    def emit(self):
        # The last worker switches to deployment even if Compose is still blocked.
        if any(r["state"]=="failed" for r in self.services.values()):
            progress(6,self.note,list(self.services.values()),downloads=list(self.assets.values()))
        elif all(r["state"] in ("done","cached") for r in self.assets.values()):
            progress(6,self.note or label("正在准备部署","Preparing deployment"),list(self.services.values()))
        else:
            progress(5,self.note or label("正在下载组件","Downloading components"),list(self.assets.values()),
                     deploying=any(r["state"]=="starting" for r in self.services.values()))

    def deploy(self,note,names=(),state="starting"):
        with self.lock:
            self.note=note
            for name in names:
                self.services[name]=dict(name=service(name),state=state)
            self.emit()

    @contextmanager
    def launching(self,note,names):
        self.deploy(note,names)
        try:
            yield
        except Exception:
            # Later worker callbacks must not replace the deployment failure.
            self.deploy(label("部署失败，请检查日志","Deployment failed. Check the log."),names,"failed")
            raise
        self.deploy(label("正在启动服务","Starting services"),names,"done")

    def acquire(self,image,workers):
        name=self.assets[image]["name"]
        last=0
        def status(state,detail="",**metrics):
            nonlocal last
            with self.lock:
                now=time.monotonic()
                old=self.assets[image]
                # The watcher runs on the same host and can age a stalled row without polling Docker.
                if state not in ("done","cached","failed"):
                    metrics["updated"]=now
                self.assets[image]=dict(name=name,state=state,detail=detail,**metrics)
                if (old["state"]!=state or old.get("layers")!=metrics.get("layers")
                        or (detail and not old.get("detail")) or now-last>=.25):
                    last=now
                    self.emit()
        def update(done,total,speed):
            size=f"{done/1048576:.1f} / {total/1048576:.1f} MiB"
            metrics=dict(pct=done*100//total)
            if speed>0 and done<total:
                metrics.update(speed=speed,eta=round((total-done)/speed))
            if done==total:
                status("assembling",size)
            else:
                status("downloading",size,**metrics)
        status("downloading")
        try:
            result=image_asset(image,update,status,workers) if image else model(update,workers,status)
        except Exception:
            status("failed")
            raise
        status(result or "done")
        log(f"{name} 就绪")

def prepare_services(images, fresh):
    parallel,workers=limits()
    groups={"paperclip":("cogniva/paperclip:","caddy:"),"openbao":("ghcr.io/openbao/",),
            "indexer":("ghcr.io/ggml-org/",),"openviking":("ghcr.io/volcengine/",)}
    if fresh:
        groups.update(web=("python:",),assistant=("nousresearch/",))
    # Count every planned service before parallel workers can report their first completion.
    downloads=Downloads(images)
    downloads.services={k:dict(name=service(k),state="waiting") for k in ("database",*groups)}
    private_dir(ROOT/".local")
    # Launch each group once its images are available. Only the main
    # thread touches Compose, volumes and initial credentials.
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool, \
            concurrent.futures.ThreadPoolExecutor(max_workers=1) as index_pool:
        index=index_pool.submit(downloads.acquire,None,workers)
        priority=("python:","cogniva/paperclip:","ghcr.io/openbao/","nousresearch/","ghcr.io/volcengine/")
        order=sorted(images,key=lambda s:next((i for i,p in enumerate(priority) if s.startswith(p)),len(priority)))
        jobs={image:pool.submit(downloads.acquire,image,workers) for image in order}
        def wait_for(prefix):
            for image,future in jobs.items():
                if image.startswith(prefix):future.result()
        if not fresh:
            for future in jobs.values():future.result()
            index.result()
        wait_for("python:")
        with downloads.launching(label("正在准备数据库和管理账号","Preparing database and admin account"),["database"]):
            log("准备私人空间、数据库和首次登录文件")
            password,_=credentials()
            dc("run","--rm","--no-deps","-T","prepare",stdin=password+"\n")
        launching=label("正在启动服务","Starting services")
        log("并行启动协作、知识与凭证服务")
        # Start heavy services as soon as their own assets are verified.
        # Compose calls stay serialized. Never expose the HTTPS listener here.
        required={name:[f for img,f in jobs.items() if img.startswith(prefix)] for name,prefix in groups.items()}
        if not all(required.values()):raise RuntimeError("缺少服务镜像")
        required["indexer"].append(index)
        required["openviking"]+=required["indexer"]
        log("准备工作空间和本地成员接口")
        while required:
            ready_now=[name for name,deps in required.items() if all(f.done() for f in deps)]
            if not ready_now:
                concurrent.futures.wait([f for deps in required.values() for f in deps if not f.done()],
                                        return_when=concurrent.futures.FIRST_COMPLETED)
                continue
            for name in ready_now:
                for future in required.pop(name):future.result()
            with downloads.launching(launching,ready_now):
                dc("up","-d",*ready_now)
        for future in jobs.values():future.result()
        tasks=[
            (label("凭证与知识库","Workspace") if fresh else label("凭证服务","Credentials"),
             ("run","--rm","--no-deps","-T","prepare","python","ops/prepare.py","bootstrap" if fresh else "vault")),
            (label("启动资料导入服务","Start archive import service"),("up","-d","archive-import")),
        ]
        if not fresh:
            tasks.append((label("助手和工作台","Assistant & web"),("up","-d","assistant","web")))
        rows=[dict(name=name,state="waiting") for name,_ in tasks]
        for row,(_,args) in zip(rows,tasks):
            row["state"]="starting"
            progress(7,rows=rows)
            try:
                dc(*args)
            except Exception:
                row["state"]="failed"
                progress(7,rows=rows)
                raise
            row["state"]="done"
        progress(7,rows=rows)

def remember_instance(confirmed=""):
    updated=dict(saved) if instance.exists() else dict(project=project,port=port,origin=origin)
    if confirmed:
        if confirmed!=updated.get("retryOrigin"):
            updated.pop("retryOrigin",None)
            updated.pop("retryUTC",None)
        if os.getenv("COGNIVA_REASON")=="limit" and os.getenv("COGNIVA_RETRY_UTC"):
            updated.update(retryOrigin=confirmed,retryUTC=os.environ["COGNIVA_RETRY_UTC"])
    if origin and (confirmed or (ROOT/".https-pending").is_file()):
        updated["origin"]=origin
    if origin and (ROOT/".release").is_file():
        updated.update(port=port,httpPort=int(os.environ["COGNIVA_HTTP_PORT"]),
                       httpsPort=int(os.environ["COGNIVA_HTTPS_PORT"]))
    if not instance.exists() or updated!=saved:
        tmp=instance.with_suffix(".next")
        tmp.write_text(json.dumps(updated),encoding="utf8")
        tmp.replace(instance)

def install():
    progress(5,label("正在检查本地组件","Checking local components"))
    marker=ROOT/".local"/project/"installed"
    # Public installs predating saved ports still own their site and TLS volumes.
    established=(ROOT/".release").is_file() and (
        (ROOT/".local"/"edge-established").is_file() or
        os.getenv("COGNIVA_EXISTING_EDGE")=="1" or
        (saved.get("origin") and not (ROOT/".https-pending").exists())
    )
    if marker.is_file() or established:
        volumes=run("docker","volume","ls","--format","{{.Name}}",capture=True).splitlines()
        required=["accounts","bao","seal","recovery","archive","paper"]
        generation=marker.read_text().strip() if marker.is_file() else ""
        if generation in ("2","3"):
            required.extend(["link","hermes"])
        if generation=="3":required.extend(["feed","ingest"])
        if established:
            edge=["site","tls"]
            receipt=ROOT/".local"/"upgrade-source.json"
            if receipt.is_file() and not (ROOT/".local"/"edge-established").is_file():
                source=json.loads(receipt.read_text("utf8"))
                if (source["after"]==hashlib.sha256((ROOT/".release").read_bytes()).hexdigest()
                        and source["version"]=="v0.3.0-preview.2"):
                    edge=["tls"]  # site was introduced in preview.3
            required.extend(edge)
        missing=[name for name in required if project+"_"+name not in volumes]
        if missing:
            raise RuntimeError("已有安装缺少数据卷，请先核对备份　"+", ".join(missing))
        if established:
            labels=run("docker","volume","inspect","--format","{{json .Labels}}",
                       *(project+"_"+key for key in edge),capture=True).splitlines()
            if len(labels)!=len(edge):raise RuntimeError("无法核对 site、tls 数据卷，请检查原安装。")
            for key,line in zip(edge,labels):
                data=json.loads(line) or {}
                if (data.get("com.docker.compose.project",project)!=project or
                        data.get("com.docker.compose.volume",key)!=key):
                    raise RuntimeError("数据卷与原安装不匹配，请核对备份　"+key)
    log("核对基础镜像。已下载的版本会复用")
    images=sorted(set(dc("--profile","setup","config","--images",capture=True).splitlines()))
    fresh=not marker.exists() and not (ROOT/".local"/project/"首次登录.txt").exists() and not instance.exists()
    if os.environ.get("SITE_DOMAIN") and (ROOT/".release").is_file():
        images=sorted(set(images)|set(run("docker","compose","-p",project,"-f","compose.yaml","-f","edge.yaml","config","--images",capture=True).splitlines()))
    prepare_services(images,fresh)
    progress(8,label("正在检查服务","Checking services"))
    log("等待基础服务通过实际检查")
    ready(180,initialize_board=not fresh)
    marker.write_text("3\n",encoding="ascii")
    if not (ROOT/".access-ports").exists():
        remember_instance()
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
        log("检查本机 Docker、Compose 和 Linux 容器环境" if action=="install" else "检查环境")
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
    if action!="install":dc("--profile","setup","config","-q")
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
        dc("stop","archive-import","assistant","web","paperclip","team-tls","openviking","indexer","openbao")
    else:
        if not sys.stdin.isatty():
            raise RuntimeError("请在本机交互终端设置新密码。")
        password=getpass.getpass("新密码（8 至 256 个字符）　")
        if password.strip()!=password or not 8<=len(password)<=256 or password!=getpass.getpass("再输入一次　"):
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
            if (ROOT/".release").is_file():
                os.environ["COGNIVA_SITE"]="1"
                os.environ.setdefault("COGNIVA_HTTP_PORT",str(saved.get("httpPort",80)))
                os.environ.setdefault("COGNIVA_HTTPS_PORT",str(saved.get("httpsPort",urlsplit(origin).port or 443)))
        main()
    except (OSError,RuntimeError,ValueError,KeyboardInterrupt) as exc:
        log("已停止。"+str(exc))
        if len(sys.argv)==1 or sys.argv[1]=="install":
            log("解决上方问题后，在此目录重跑安装命令即可继续。")
        sys.exit(1)
