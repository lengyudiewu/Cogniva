"""Release preparation only. No credentials, uploads or registry pushes."""
import argparse
import gzip
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ops import download

def export(tag, folder, existing=False):
    if not re.fullmatch(r"v[0-9]+(?:[.-][0-9a-z]+)+",tag):
        raise ValueError("Invalid release tag")
    image = re.search(r"image: (cogniva/paperclip:[\w.-]+)",(ROOT/"compose.yaml").read_text("utf8"))[1]
    if not existing:
        subprocess.run(["docker","build","--platform","linux/amd64","-t",image,
                        str(ROOT/"paperclip")],check=True)
    release=image.split(":")[1]
    identity=subprocess.check_output(["docker","image","inspect",image,"--format",
        '{{.Os}}/{{.Architecture}} {{index .Config.Labels "io.cogniva.paperclip.release"}}'],text=True)
    if identity.strip()!="linux/amd64 "+release:raise ValueError("Wrong image")
    folder.mkdir(mode=0o700,parents=True,exist_ok=False)
    archive=folder/"paperclip-linux-amd64.tar.gz"
    with archive.open("xb") as out, gzip.GzipFile(filename="",fileobj=out,mode="wb",compresslevel=1,mtime=0) as gz:
        with subprocess.Popen(["docker","image","save",image],stdout=subprocess.PIPE) as save:
            try:
                shutil.copyfileobj(save.stdout,gz,1024*1024)
            finally:
                save.stdout.close()
            if save.wait():raise RuntimeError("docker save failed")
    if archive.stat().st_size>=2**31:raise RuntimeError("Release asset too large")
    meta=dict(download.manifest(archive,32*1024*1024),tag=tag,release=release)
    (folder/"prebuilt.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf8")
    print(meta["size"],meta["sha256"])

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("output",type=Path)
    parser.add_argument("--existing",action="store_true")
    args=parser.parse_args()
    export(args.tag,args.output,args.existing)
