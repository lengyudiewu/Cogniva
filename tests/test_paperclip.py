"""Paperclip packaging checks with a fake Docker CLI and disposable files."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "2026.1221.0-r1"
IMAGE = "cogniva/paperclip:" + RELEASE


class PackagingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        root = patch.object(install, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        cli = patch.object(install, "run")
        self.docker = cli.start()
        self.addCleanup(cli.stop)

    def archive(self):
        dest = self.root / "offline" / "paperclip.tar"
        dest.parent.mkdir()
        dest.write_bytes(b"test")
        dest.with_suffix(".sha256").write_text(hashlib.sha256(b"test").hexdigest(), "ascii")
        return dest

    def test_reuse_or_reject(self):
        self.docker.return_value = RELEASE + "\n"
        install.paperclip_image(IMAGE)
        self.docker.return_value = "unknown"
        with self.assertRaises(RuntimeError):
            install.paperclip_image(IMAGE)
        self.assertEqual([c.args[1:3] for c in self.docker.call_args_list], [("image","inspect")]*2)

    def test_archive(self):
        archive = self.archive()
        self.docker.side_effect = [None, None, RELEASE]
        install.paperclip_image(IMAGE)
        self.docker.assert_any_call("docker","load","-i",str(archive))

    def test_damaged_archive(self):
        self.archive().write_bytes(b"truncated")
        self.docker.return_value = None
        with self.assertRaisesRegex(RuntimeError,"校验失败"):
            install.paperclip_image(IMAGE)
        self.assertEqual(self.docker.call_count,1)

    def test_build_source_only(self):
        self.docker.side_effect = [None, "", RELEASE, RELEASE]
        install.paperclip_image(IMAGE)
        self.docker.assert_any_call("docker","build","-t",IMAGE,"--output",
            "type=image,compression=zstd,compression-level=1",str(self.root/"paperclip"),
            capture=True,optional=True)

    def test_missing_fast_export_falls_back(self):
        self.docker.side_effect = [None, "", None, None, RELEASE]
        install.paperclip_image(IMAGE)
        self.docker.assert_any_call("docker","build","-t",IMAGE,str(self.root/"paperclip"))

    def test_verified_release_archive(self):
        (self.root/"paperclip").mkdir()
        (self.root/"offline").mkdir()
        bundle = self.root/"offline"/"paperclip-linux-amd64.tar.gz"
        bundle.write_bytes(b"fixture")
        meta = dict(install.download.manifest(bundle,4), release=RELEASE, tag="v1.0.0")
        (self.root/"paperclip"/"prebuilt.json").write_text(json.dumps(meta),"utf8")
        self.docker.side_effect = [None,None,RELEASE,None]
        with patch.object(install, "private_dir", side_effect=lambda d:d.mkdir(exist_ok=True)):
            install.paperclip_image(IMAGE)
            self.docker.assert_any_call("docker","load","-i",str(bundle))
            bundle.write_bytes(b"bad")
            with self.assertRaisesRegex(RuntimeError,"校验失败"):
                install.paperclip_image(IMAGE)
        self.assertEqual(self.docker.call_count,4)

    def test_release_matches_lock(self):
        lock = json.loads((ROOT/"paperclip"/"package-lock.json").read_text("utf8"))
        for name in ("paperclipai","@paperclipai/server"):
            self.assertEqual(lock["packages"]["node_modules/"+name]["version"], RELEASE.split("-")[0])
        self.assertIn(IMAGE, (ROOT/"compose.yaml").read_text("utf8"))
        self.assertIn(RELEASE, (ROOT/"paperclip"/"Dockerfile").read_text("utf8"))
