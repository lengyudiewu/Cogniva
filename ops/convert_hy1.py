"""Convert one experimental HY1 batch to a history-only private content package."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import uuid
import zipfile
import zlib

if __name__=="__main__":sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio
import archive

def convert(source,target):
    valid=lambda condition:studio.ensure(condition,"api.backup_corrupt")
    valid(source.stat().st_size<=16*1024*1024)
    raw=source.read_bytes()
    valid(raw.startswith(b"HY1:"))
    compressed=base64.b64decode(raw[4:],validate=True)
    digest=hashlib.sha256(compressed).hexdigest()
    valid(source.name=="batch-"+digest+".txt")
    decoder=zlib.decompressobj()
    data=decoder.decompress(compressed,64*1024*1024)
    valid(decoder.eof and not decoder.unused_data)
    logs={}
    for rec in json.loads(data):
        key=rec["id"]
        valid(rec["version"]==2 and rec["category"] in ("main","child","exec","extra"))
        if re.fullmatch("log-[a-f0-9]{32}",key):key=str(uuid.uuid5(uuid.NAMESPACE_URL,"hy1:"+key))
        valid(archive.ID.fullmatch(key) and key not in logs and rec["messages"])
        items=[]
        for msg in rec["messages"]:
            when=msg.get("created_at")
            if isinstance(when,(int,float)):
                when=datetime.fromtimestamp(when/1000 if when>1e11 else when,timezone.utc).isoformat()
            items.append(dict(role=msg["role"],text=msg["content"],timestamp=when))
        logs[key]=b"".join(archive.encode(key,i,items[i:i+100]) for i in range(0,len(items),100))
    valid(logs)
    meta=dict(format="cogniva-content-1",scopes=["history"],created=int(time.time()),packages=[],
              sessions=len(logs),omittedTurns=0,source="HY1:"+digest)
    with zipfile.ZipFile(target,"x",compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("manifest.json",json.dumps(meta))
        bundle.writestr("workspace/conversations.jsonl",b"")
        for key,block in logs.items():
            bundle.writestr("feed/"+archive.path(key).relative_to(archive.FEED).as_posix(),block)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("target",type=Path)
    args=parser.parse_args()
    try:convert(args.source,args.target)
    except studio.Issue as exc:parser.error(str(exc))
    except (KeyError,TypeError,ValueError,OverflowError,OSError,zlib.error):parser.error("api.backup_corrupt")
