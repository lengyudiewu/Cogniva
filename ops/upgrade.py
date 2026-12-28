"""Apply a versioned source delta only. No database, credentials or volume operations."""
from pathlib import Path
import hashlib,json,os,shutil,sys

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def apply(source,root):
    source=source.absolute()
    root=root.absolute()
    updates=json.loads((source/"ops/previous.json").read_text("utf8"))
    release=(root/".release").read_text("ascii").splitlines()
    version=release[0].split()[0]
    if version=="v0.3.0-preview.12":
        if release[1:]!=["6a37d70dca0cb1a1f8d7b524895be9438086cd80dc76f070caf8aa89b3a434d5"]:
            raise SystemExit("Unsupported build")
    elif version=="v0.3.0-preview.11":
        if release[1:]!=["fbb914adfd7305247420167aa379eee21b6fbe3cfa8cfa283ca68f7a5774da8b"]:
            raise SystemExit("Unsupported build")
    elif version=="v0.3.0-preview.10-r2":
        if release[1:]!=["d9382850509f87143f61a67c5289fb697c6f40124b29b8d23441d3ae50dfe473"]:
            raise SystemExit("Unsupported build")
    elif version=="v0.3.0-preview.10":
        if release[1:]!=["697c433a3581508df0ba3eca0216ad69b5090f1dfd01960a41b2b5e0e1661357"]:
            raise SystemExit("Unsupported build")
    elif version not in ("v0.3.0-preview.2","v0.3.0-preview.3","v0.3.0-preview.4","v0.3.0-preview.5","v0.3.0-preview.6","v0.3.0-preview.7"):
        raise SystemExit("Unsupported release")
    # R3 introduced a package checksum on the second line.
    if version=="v0.3.0-preview.7":
        if len(release)>1:
            revisions={
                "1fea093638e83e53ebb7ceaa45f404d9ae11ae9ddd0c7cacebc981a9b75c92f0":"-r3",
                "6d8aa4f80d12eba2d0310219343432091c963dc329786e18560258c00ce88fe0":"-r4",
                "95525c3b3901b2b5c24ab2a4432bfdd11815013dcad60333795a306dcfe95fa1":"-r5",
                "87614b52f7b7829326364d2fbd4b837d961c42e8b7da2575bae9b6c9c7527deb":"-r6",
                "c5e0ba4431791bed5247b25f8fe895608cc3b0142f9ea17153b60c0c10599cf3":"-r7",
                "b6a8de9300b432d1a1302ab0f73a175c70326dcf12e866ccf612cd9d142b2a30":"-r8",
                "cad5833b97a07bdb28d3d33ba6932b6914750d022c2151b6f27577eae34254b4":"-r9",
            }
            if release[1] not in revisions:
                raise SystemExit("Unsupported build")
            version+=revisions[release[1]]
        elif (root/"web/cogniva.svg").is_file():
            version+="-r2"
    if version not in updates:raise SystemExit("No verified upgrade path from "+version)
    updates=updates[version]
    backup=root/".local"/(version.split("-",1)[1]+"-original")
    if ".release" in updates or ".https-pending" in updates:raise SystemExit("Invalid release manifest")
    for name,expected in [*updates.items(),(".release",digest(root/".release"))]:
        dest=root/name
        package=source/name
        saved=backup/name
        if (not name or ".." in Path(name).parts or Path(name).is_absolute() or ".local" in Path(name).parts
            or dest.resolve()!=dest or not dest.is_relative_to(root)
            or package.resolve()!=package or not package.is_relative_to(source) or not package.is_file()
            or saved.resolve()!=saved or not saved.is_relative_to(backup)
            or any(x.exists() and not x.is_dir() for x in dest.parents if x.is_relative_to(root))
            or dest.with_name(dest.name+".cogniva-next").exists()):
            raise SystemExit("Unexpected path: "+name)
        if dest.exists() and digest(dest) not in (expected,digest(package)):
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
        dest.parent.mkdir(parents=True,exist_ok=True)
        tmp=dest.with_name(dest.name+".cogniva-next")
        with tmp.open("xb") as out:
            out.write((source/name).read_bytes())
        tmp.replace(dest)
    print("Saved originals in",backup)

if __name__=="__main__":
    apply(Path(__file__).resolve().parents[1],Path(sys.argv[1]))
