"""The release delta must add nested native plugin files without touching instance data."""
from contextlib import redirect_stdout
from pathlib import Path
import io,json,sys,tempfile,unittest
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/"ops")]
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
