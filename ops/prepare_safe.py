"""Offline staging for CPython 3.13 on Linux amd64, before mounting ops read-only."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def prepare(root=ROOT):
    packages = {"cryptography", "cffi", "pycparser"}
    wheels = []
    for name, _, digest in json.loads((root / "wheels.json").read_bytes()):
        package = Path(name).name.split("-", 1)[0]
        if package in packages:
            data = (root / name).read_bytes()
            if sha256(data).hexdigest() != digest:
                raise ValueError("Unexpected wheel: " + name)
            wheels.append(data)
            packages.remove(package)
    if packages:
        raise ValueError("Missing wheel pins: " + ", ".join(sorted(packages)))

    # These pinned wheels are flat site-packages trees, including license notices.
    target = root / "ops" / "_safe"
    for data in wheels:
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(target)


if __name__ == "__main__":
    prepare()
