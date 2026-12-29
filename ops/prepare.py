"""First boot only. The web container never mounts the seal or recovery volumes."""
import base64
import json
import os
from pathlib import Path
import secrets
import sys
from time import sleep
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

sys.path.insert(0,"/app")
from app import initialize

def save(path,raw,uid=0):
    tmp=path.with_suffix(".new")
    with tmp.open("w") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.chown(tmp,uid,-1)
    tmp.replace(path)

def native_compile(path):
    # Preserve existing site-specific options. The managed runtime has no shell,
    # no Docker socket, no host ports and no provider access outside the network.
    config=json.loads(path.read_text())
    changed=False
    # The bundled BGE encoder accepts 512 WordPiece tokens. OpenViking
    # estimates up to four Latin characters per token. Reserve space for its
    # marker and boundary tokens. Only the embedding input is bounded.
    embedding=config.get("embedding") or {}
    dense=embedding.get("dense") or {}
    if (dense.get("model")=="bge-small-zh-v1.5" and dense.get("api_base")=="http://indexer:8080/v1"
        and not embedding.get("sparse") and not embedding.get("hybrid")):
        # Keep the native shard registry on upgrade. Only new stores can
        # select a new shard count. An operator-provided block always wins.
        if ("expiry" not in config and
            (config.get("storage") or {}).get("workspace")=="/app/.openviking/data"):
            config["expiry"]={"publisher_separate_process":False,"callback_poll_seconds":4.0}
            changed=True
        for key,value in (("max_input_tokens",120),("text_source","summary_first")):
            if key not in embedding:
                embedding[key]=value
                changed=True
    memory=config.setdefault("memory",{})
    for option in ("session_skill_extraction_enabled","link_enabled"):
        if option not in memory:
            memory[option]=True
            changed=True
    if "compile_api" not in config:
        config["compile_api"]={"scheduler_enabled":True,"scheduler_backend":"sqlite",
                               "poll_interval_ms":3000}
        changed=True
    if "encryption" not in config:
        config["encryption"]={"local":{"key_file":"/app/.openviking/master.key"}}
        changed=True
    if "bot" not in config:
        changed=True
        config["bot"]={"compile":{"mode":"simple","worker_concurrency":1},
                       "sandbox":{"backend":"direct","backends":{"direct":{
                           "allow_exec":False,"allow_compile_exec":False}}}}
    if "vlm" not in config:
        changed=True
        config["vlm"]=dict(provider="openai",api_base="http://web:8080/internal/knowledge/v1",
                           model="knowledge",api_key=secrets.token_urlsafe(36),
                           max_retries=1,max_concurrent=2)
    if changed:save(path,json.dumps(config))

def prepare():
    if Path("/site").is_dir():
        os.chown("/site",10001,10001)
        Path("/site").chmod(0o755)
    link=Path("/link")
    link.chmod(0o700)
    os.chown(link,10001,10001)
    home=Path("/state")
    home.chmod(0o700)
    os.chown(home,10001,10001)
    key=Path("/seal/key")
    backup=Path("/recovery/initial.json")
    if not key.exists():
        if backup.exists() or (home/"space.db").exists():
            raise SystemExit("解封材料缺失，请用对应备份恢复。")
        save(key,base64.b64encode(secrets.token_bytes(32)).decode(),100)
    ov=Path("/archive/ov.conf")
    if not ov.exists():
        if (home/"space.db").exists():
            raise SystemExit("缺少知识库配置，请从备份恢复。")
        save(ov,json.dumps({"server":{"host":"0.0.0.0","port":1933,
             "root_api_key":secrets.token_urlsafe(48),"cors_origins":[]},
             "embedding":{"dense":{"provider":"openai","api_base":"http://indexer:8080/v1",
             "model":"bge-small-zh-v1.5","dimension":512,"encoding_format":"float"}},
             "expiry":{"publisher_separate_process":False,"shard_count":4,"callback_poll_seconds":2.0},
             "storage":{"workspace":"/app/.openviking/data"}}))
    native_compile(ov)
    os.setgid(10001)
    os.setuid(10001)
    initialize(sys.stdin.readline().strip())

def vault():
    base="http://openbao:8200/v1/sys/init"
    backup=Path("/recovery/initial.json")
    for _ in range(40):
        try:
            with urlopen(base,timeout=3) as r:
                ready=json.load(r)["initialized"]
            break
        except (URLError,TimeoutError):
            sleep(1)
    else:
        raise SystemExit("凭证服务未就绪。")
    if ready:
        if not backup.exists():
            raise SystemExit("已有凭证服务缺少初始化记录，请恢复对应备份。")
        return
    if backup.exists():
        raise SystemExit("检测到凭证库数据丢失，停止以保留恢复材料。")
    req=Request(base,method="PUT",data=json.dumps(
        {"recovery_shares":1,"recovery_threshold":1}).encode())
    try:
        with urlopen(req,timeout=12) as r:
            result=json.load(r)
    except HTTPError as e:
        raise SystemExit(json.load(e).get('errors', ['初始化失败']))
    save(backup,json.dumps(result))
    if not result.get("recovery_keys_base64") or not result.get("root_token"):
        raise SystemExit("请核对凭证库初始化结果。")

def prepare_files():
    # Only this child directory belongs to the optional file store.
    if Path("/resources").is_dir():
        files=Path("/resources/files")
        files.mkdir(mode=0o700,exist_ok=True)
        if files.resolve()!=files:raise SystemExit("资源目录异常")
        os.chown(files,10001,10001)

def main():
    os.umask(0o077)
    prepare_files()
    if sys.argv[1:] in (["vault"],["bootstrap"]):
        import locker
        vault()
        locker.provision()
        import knowledge_setup
        knowledge_setup.provision()
        if sys.argv[1:]==["bootstrap"]:
            # Provision in the same short-lived setup container. Neither web nor
            # the assistant has access to the recovery volume.
            from app import probe
            import board
            from time import monotonic
            deadline=monotonic()+180
            while not probe("paperclip"):
                if monotonic()>=deadline:raise SystemExit("Paperclip 启动超时")
                sleep(.5)
            board.setup()
    else:
        prepare()

if __name__=="__main__":main()
