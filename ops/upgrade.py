"""Apply the preview.2 source delta only. No database, credentials or volume operations."""
from pathlib import Path
import hashlib,json,os,shutil,sys

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def apply(source,root):
    updates=json.loads((source/"ops/previous.json").read_text("utf8"))
    backup=root/".local"/"preview.2-original"
    for name,expected in updates.items():
        dest=root/name
        if dest.is_symlink() or dest.resolve()!=dest:
            raise SystemExit("Unexpected path: "+name)
        if dest.exists() and digest(dest) not in (expected,digest(source/name)):
            raise SystemExit("Local changes, nothing replaced: "+name)
        if not dest.exists() and expected:
            raise SystemExit("Missing original file: "+name)
    if backup.resolve()!=backup:
        raise SystemExit("Unexpected backup directory")
    backup.mkdir(parents=True,exist_ok=True,mode=0o700)
    for name in [*updates,".release"]:
        dest=root/name
        saved=backup/name
        if dest.exists() and not saved.exists():
            saved.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(dest,saved)
        tmp=dest.with_name(dest.name+".cogniva-next")
        with tmp.open("xb") as out:
            out.write((source/name).read_bytes())
        tmp.replace(dest)
    print("Saved originals in .local/preview.2-original")

if __name__=="__main__":
    apply(Path(__file__).resolve().parents[1],Path(sys.argv[1]))
