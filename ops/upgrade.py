"""Apply a versioned source delta only. No database, credentials or volume operations."""
from pathlib import Path
import hashlib,json,os,shutil,sys,tempfile

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def staged_copy(source,target,expected):
    # A killed process can leave a partial staging file. Never reuse a name
    # or treat a staging file as a committed backup.
    target.parent.mkdir(parents=True,exist_ok=True)
    staged=tempfile.NamedTemporaryFile(dir=target.parent,prefix=".cogniva-",delete=False)
    tmp=Path(staged.name)
    try:
        with staged,source.open("rb") as data:
            shutil.copyfileobj(data,staged)
            staged.flush()
            os.fsync(staged.fileno())
        if digest(tmp)!=expected:raise SystemExit("Copy verification failed: "+str(target))
        shutil.copystat(source,tmp)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)

def apply(source,root):
    source=source.absolute()
    root=root.absolute()
    updates=json.loads((source/"ops/previous.json").read_text("utf8"))
    release=(root/".release").read_text("ascii").splitlines()
    version=release[0].split()[0]
    if version=="v0.3.0-preview.15":
        if release[1:]!=["04247b820d7d40f9876486181bcdba349cd12e07a8c555e45bcb8779d06b5d44"]:
            raise SystemExit("Unsupported build")
    elif version=="v0.3.0-preview.14":
        if release[1:]!=["84fc964ab1345cd128584a9dff2bb661a5050fc492898c0b80b9d3c9192ab70f"]:
            raise SystemExit("Unsupported build")
    elif version=="v0.3.0-preview.13":
        if release[1:]!=["2228a1cad851b9167619be818e6339a597e6d4dd7e4c8ccddef343edf555262b"]:
            raise SystemExit("Unsupported build")
    elif version=="v0.3.0-preview.12":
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
    # The first preview.7 delta adds the very icon that distinguishes r2.
    # Bind the original build to this package before replacing any file.
    receipt=root/".local"/"upgrade-source.json"
    if receipt.resolve()!=receipt:raise SystemExit("Unexpected upgrade record path")
    previous=json.loads(receipt.read_text("utf8")) if receipt.exists() else {}
    before=digest(root/".release")
    resume=previous.get("before")==before
    if previous and not resume and previous.get("after")!=before:
        raise SystemExit("Unexpected upgrade source")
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
        elif resume:
            if previous.get("version") not in (version,version+"-r2"):raise SystemExit("Unexpected original build")
            version=previous["version"]
        elif (root/"web/cogniva.svg").is_file():
            version+="-r2"
    if version not in updates:raise SystemExit("No verified upgrade path from "+version)
    record=dict(version=version,before=before,after=digest(source/".release"),manifest=digest(source/"ops/previous.json"))
    if resume and previous!=record:raise SystemExit("Resume with the original upgrade package")
    updates=updates[version]
    backup=root/".local"/(version.split("-",1)[1]+"-original")
    if ".release" in updates or ".https-pending" in updates:raise SystemExit("Invalid release manifest")
    if backup.resolve()!=backup:
        raise SystemExit("Unexpected backup directory")
    plan=[]
    for name,expected in [*updates.items(),(".release",digest(root/".release"))]:
        dest=root/name
        package=source/name
        saved=backup/name
        if (not name or ".." in Path(name).parts or Path(name).is_absolute() or ".local" in Path(name).parts
            or dest.resolve()!=dest or not dest.is_relative_to(root)
            or package.resolve()!=package or not package.is_relative_to(source) or not package.is_file()
            or saved.resolve()!=saved or not saved.is_relative_to(backup)
            or any(x.exists() and not x.is_dir() for x in dest.parents if x.is_relative_to(root))):
            raise SystemExit("Unexpected path: "+name)
        new=digest(package)
        actual=digest(dest) if dest.is_file() else None
        if dest.exists() and (not actual or actual not in (expected,new)):
            raise SystemExit("Local changes, nothing replaced: "+name)
        if not actual and expected:
            raise SystemExit("Missing original file: "+name)
        if saved.exists() and (not saved.is_file() or digest(saved)!=(expected or new)):
            raise SystemExit("Invalid backup, restore the original: "+name)
        if expected and actual!=expected and not saved.is_file():
            raise SystemExit("Missing original backup: "+name)
        # Legacy interrupted writes may be consumed only with a verified
        # original and exact package bytes. Leave unknown files untouched.
        legacy=dest.with_name(dest.name+".cogniva-next")
        if legacy.is_symlink() or (legacy.exists() and (not legacy.is_file()
                or digest(legacy)!=new or not backup.is_dir() or (expected and not saved.exists()))):
            raise SystemExit("Unexpected path: "+name)
        plan.append((dest,package,saved,legacy,expected,new))
    backup.mkdir(parents=True,exist_ok=True,mode=0o700)
    if not resume:
        stream=tempfile.NamedTemporaryFile("w",dir=receipt.parent,encoding="utf8",delete=False)
        tmp=Path(stream.name)
        try:
            with stream:
                json.dump(record,stream)
                stream.flush()
                os.fsync(stream.fileno())
            tmp.replace(receipt)
        finally:
            tmp.unlink(missing_ok=True)
    for dest,package,saved,legacy,expected,new in plan:
        if expected and not saved.exists():
            staged_copy(dest,saved,expected)
        if legacy.exists():
            legacy.replace(dest)
        elif not dest.exists() or digest(dest)!=new:
            staged_copy(package,dest,new)
    print("Saved originals in",backup)

if __name__=="__main__":
    apply(Path(__file__).resolve().parents[1],Path(sys.argv[1]))
