"""The release delta must add nested native plugin files without touching instance data."""
from contextlib import redirect_stdout
from pathlib import Path
import io,json,sys,tempfile,unittest
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/"ops")]
from unittest.mock import patch
import upgrade


class Upgrade(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dest=Path(d.name)/"instance"
        self.src=Path(d.name)/"candidate"
        (self.dest/".local").mkdir(parents=True)
        (self.dest/".local/owner.txt").write_text("preserve")
        (self.dest/".release").write_text("v0.3.0-preview.7 example.invalid\n"
            "cad5833b97a07bdb28d3d33ba6932b6914750d022c2151b6f27577eae34254b4\n")
        (self.dest/"app.py").write_text("old")
        (self.src/".release").parent.mkdir()
        (self.src/".release").write_text("next build")
        (self.src/"app.py").write_text("new")
        self.plugin="ops/plugins/openviking/assets/config.json"
        (self.src/self.plugin).parent.mkdir(parents=True)
        (self.src/self.plugin).write_text("{}")
        self.files={"app.py":upgrade.digest(self.dest/"app.py"),self.plugin:None}

    def apply(self,version="v0.3.0-preview.7-r9"):
        (self.src/"ops/previous.json").write_text(json.dumps({version:self.files}))
        with redirect_stdout(io.StringIO()):
            upgrade.apply(self.src,self.dest)

    def test_current_preview_requires_the_published_archive(self):
        version="v0.3.0-preview.16"
        release=self.dest/".release"
        release.write_text(version+" example.invalid\nunknown\n")
        with self.assertRaisesRegex(SystemExit,"Unsupported build"):self.apply(version)
        self.assertEqual((self.dest/"app.py").read_text(),"old")
        release.write_text(version+" example.invalid\n9d5f91818731af69da57997704cee7143a3af34aaf281750c7d64aca32996f5f\n")
        self.apply(version)
        self.assertEqual((self.dest/"app.py").read_text(),"new")

    def test_resume_interrupted_replace(self):
        replace=Path.replace
        def interrupted(path,dest):
            if dest==self.dest/self.plugin:raise OSError("interrupted")
            return replace(path,dest)
        with patch.object(Path,"replace",interrupted), self.assertRaises(OSError):
            self.apply()
        self.assertEqual((self.dest/"app.py").read_text(),"new")
        self.assertIn("preview.7",(self.dest/".release").read_text())
        self.apply()
        self.assertEqual((self.dest/".local/preview.7-r9-original/app.py").read_text(),"old")
        self.assertEqual((self.dest/".release").read_text(),"next build")

    def test_backup_interruption_retry(self):
        backup=self.dest/".local/preview.7-r9-original/app.py"
        replace=Path.replace
        def interrupted(path,dest):
            if dest==backup:raise OSError("interrupted")
            return replace(path,dest)
        with patch.object(Path,"replace",interrupted),self.assertRaises(OSError):
            self.apply()
        self.assertFalse(backup.exists())
        self.assertEqual((self.dest/"app.py").read_text(),"old")
        self.apply()
        self.assertEqual(backup.read_text(),"old")

    def test_legacy_interruption_exact_content(self):
        backup=self.dest/".local/preview.7-r9-original/app.py"
        backup.parent.mkdir()
        backup.write_text("old")
        (self.dest/"app.py").write_text("new")
        legacy=Path(str(self.dest/self.plugin)+".cogniva-next")
        legacy.parent.mkdir(parents=True)
        legacy.write_text("{}")
        self.apply()
        self.assertFalse(legacy.exists())
        self.assertEqual((self.dest/self.plugin).read_text(),"{}")
        self.assertEqual(backup.read_text(),"old")

    def test_incomplete_backup_cannot_stand_in_for_original(self):
        backup=self.dest/".local/preview.7-r9-original/app.py"
        backup.parent.mkdir()
        backup.write_bytes(b"o")
        with self.assertRaisesRegex(SystemExit,"backup"):self.apply()
        self.assertEqual((self.dest/"app.py").read_text(),"old")
        self.assertEqual(backup.read_bytes(),b"o")

    def test_foreign_staging_is_preserved(self):
        other=self.dest/"app.py.cogniva-next"
        other.write_bytes(b"unknown")
        with self.assertRaisesRegex(SystemExit,"Unexpected path"):self.apply()
        self.assertEqual(other.read_bytes(),b"unknown")

    def test_original_preview7_resume_after_icon(self):
        initial="v0.3.0-preview.7"
        (self.dest/".release").write_text(initial+" example.invalid\n")
        icon="web/cogniva.svg"
        (self.src/"web").mkdir()
        (self.src/icon).write_text("new icon")
        versions={initial:{"app.py":self.files["app.py"],icon:None,self.plugin:None},
                  initial+"-r2":dict(self.files)}
        (self.src/"ops/previous.json").write_text(json.dumps(versions))
        replace=Path.replace
        def interrupted(path,dest):
            if dest==self.dest/self.plugin:raise OSError("after icon")
            return replace(path,dest)
        with patch.object(Path,"replace",interrupted), self.assertRaises(OSError):
            upgrade.apply(self.src,self.dest)
        self.assertEqual((self.dest/icon).read_text(),"new icon")
        (self.src/".release").write_text("different build")
        with self.assertRaisesRegex(SystemExit,"original upgrade package"):
            upgrade.apply(self.src,self.dest)
        (self.src/".release").write_text("next build")
        upgrade.apply(self.src,self.dest)
        self.assertEqual((self.dest/".local/preview.7-original/app.py").read_text(),"old")
        self.assertFalse((self.dest/".local/preview.7-r2-original").exists())

    def test_preview7_r2_with_original_icon(self):
        (self.dest/".release").write_text("v0.3.0-preview.7 example.invalid\n")
        (self.dest/"web").mkdir()
        (self.dest/"web/cogniva.svg").write_text("existing r2 icon")
        self.apply("v0.3.0-preview.7-r2")
        self.assertEqual((self.dest/".local/preview.7-r2-original/app.py").read_text(),"old")

    def test_add_plugin_preserve_previous(self):
        self.apply()
        self.assertEqual((self.dest/self.plugin).read_text(),"{}")
        self.assertEqual((self.dest/".local/owner.txt").read_text(),"preserve")
        self.assertEqual((self.dest/"app.py").read_text(),"new")
        self.assertEqual((self.dest/".local/preview.7-r9-original/app.py").read_text(),"old")
        self.assertEqual((self.dest/".release").read_text(),"next build")

    def test_local_plugin_prevents_partial_upgrade(self):
        (self.dest/self.plugin).parent.mkdir(parents=True)
        (self.dest/self.plugin).write_text("custom")
        with self.assertRaisesRegex(SystemExit,"Local changes"):self.apply()
        self.assertEqual((self.dest/"app.py").read_text(),"old")

    def test_instance_directory_is_never_a_program_path(self):
        self.files[".local/owner.txt"]=None
        with self.assertRaisesRegex(SystemExit,"Unexpected path"):self.apply()
        self.assertEqual((self.dest/".local/owner.txt").read_text(),"preserve")
        self.assertEqual((self.dest/"app.py").read_text(),"old")

    def test_skip_unrecognized_build(self):
        (self.dest/".release").write_text("v0.3.0-preview.7 example.invalid\nother\n")
        with self.assertRaisesRegex(SystemExit,"Unsupported build"):self.apply()
        self.assertFalse((self.dest/self.plugin).exists())

    def test_preview10_resume_pending_import(self):
        version="v0.3.0-preview.10"
        release=version+" example.invalid\n697c433a3581508df0ba3eca0216ad69b5090f1dfd01960a41b2b5e0e1661357\n"
        (self.dest/".release").write_text(release)
        pending=self.dest/".https-pending"
        pending.write_bytes(b"import\n")
        # Simulate one file already installed before the release marker changed.
        (self.dest/self.plugin).parent.mkdir(parents=True)
        (self.dest/self.plugin).write_text("{}")
        self.apply(version)
        backup=self.dest/".local/preview.10-original"
        self.assertEqual((backup/".release").read_text(),release)
        self.assertEqual((backup/"app.py").read_text(),"old")
        self.assertEqual((self.dest/"app.py").read_text(),"new")
        self.assertEqual((self.dest/".release").read_text(),"next build")
        self.assertEqual((self.dest/".local/owner.txt").read_text(),"preserve")
        self.assertEqual(pending.read_bytes(),b"import\n")

    def test_preview10_requires_exact_build(self):
        version="v0.3.0-preview.10"
        for suffix in ("","other\n","0"*64+"\n"):
            with self.subTest(suffix=suffix):
                (self.dest/".release").write_text(version+" example.invalid\n"+suffix)
                with self.assertRaisesRegex(SystemExit,"Unsupported build"):
                    self.apply(version)
                self.assertEqual((self.dest/"app.py").read_text(),"old")
                self.assertFalse((self.dest/".local/preview.10-original").exists())

    def test_pending_marker_is_not_a_program_file(self):
        self.files[".https-pending"]=None
        (self.src/".https-pending").write_text("choose")
        with self.assertRaisesRegex(SystemExit,"Invalid release manifest"):
            self.apply()
        self.assertFalse((self.dest/".https-pending").exists())
