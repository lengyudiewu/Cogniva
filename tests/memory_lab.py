"""Run only in a fresh, internal-only memory_lab deployment with the fixture inference service."""
import os, sys, time, secrets, json
from pathlib import Path

assert os.environ.get("COGNIVA_NATIVE_LAB")=="1"
assert os.environ["HERMES_HOME"].startswith("/opt/data")
assert json.loads((Path(os.environ["HERMES_HOME"])/"config.yaml").read_text())["model"]["base_url"]=="http://lab:8111/v1"
from hermes_cli.env_loader import load_hermes_dotenv
load_hermes_dotenv()
from plugins.memory import load_memory_provider
from agent.memory_manager import MemoryManager

identity=sys.argv[1]
assert identity in ("personal","workbench")
m=MemoryManager()
p=load_memory_provider("openviking")
sid="cv-lab-"+secrets.token_hex(7)
p.initialize(sid,platform="api_server")
m.add_provider(p)
try:
    assert p._user==identity and p._api_key and p._account=='cogniva'
    query="纸样应该用什么颜色？"
    m.on_turn_start(1,query)
    recall=m.prefetch_all(query,session_id=sid)
    print("native profile",identity,"recall contains marker","CZ-527" in recall)
    hist=[]
    if sys.argv[2]=="write":
        assert identity=="personal"
        question="请记住纸样只用靛蓝色，代号 CZ-527。"
        answer="纸样用靛蓝色。"
        hist=[dict(role='user',content=question),dict(role='assistant',content=answer)]
        m.sync_all(question,answer,session_id=sid,messages=hist)
        m.flush_pending(timeout=12)
        time.sleep(.5)
    else:
        assert ("CZ-527" in recall)==(identity=="personal")
    m.on_session_end(hist)
    m.flush_pending(timeout=12)
finally:m.shutdown_all()
