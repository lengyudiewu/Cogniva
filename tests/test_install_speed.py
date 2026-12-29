import io
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

from ops import download, increment


class Reply(io.BytesIO):
    def __init__(self, data, interval=None):
        super().__init__(data)
        self.status = 206 if interval else 200
        self.headers = {"Content-Range":interval}


class FetchTest(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        source=Path(folder.name)/"source"
        self.data=b"abcdefghi"
        source.write_bytes(self.data)
        self.meta=download.manifest(source,3)
        self.out=source.parent/"model.bin"

    def fetch(self,func):
        with patch.object(download.urllib.request,"urlopen",side_effect=func):
            download.fetch("https://example.invalid/model",self.out,self.meta,2,lambda *a:None)

    def test_concurrent_resume(self):
        folder=self.out.parent/"model.bin.pieces"
        folder.mkdir()
        (folder/"0").write_bytes(b"abc")
        (folder/"1").write_bytes(b"d")
        (folder/"2").write_bytes(b"bad")
        seen=set()
        barrier=threading.Barrier(2,timeout=3)
        def send(req,timeout):
            start,end=map(int,req.get_header("Range")[6:].split("-"))
            seen.add((start,end))
            barrier.wait()
            return Reply(self.data[start:end+1],f"bytes {start}-{end}/9")
        self.fetch(send)
        self.assertEqual(seen,{(4,5),(6,8)})
        self.assertEqual(self.out.read_bytes(),self.data)
        self.assertFalse(folder.exists())

    def test_partial_drop_retries_remaining_bytes(self):
        seen=[]
        def send(req,timeout):
            start,end=map(int,req.get_header("Range")[6:].split("-"))
            seen.append((start,end))
            part=self.data[start:start+1] if start==0 else self.data[start:end+1]
            return Reply(part,f"bytes {start}-{end}/9")
        self.fetch(send)
        self.assertIn((1,2),seen)
        self.assertEqual(self.out.read_bytes(),self.data)

    def test_range_ignored_or_wrong(self):
        for interval in [None,"bytes 0-2/999"]:
            self.fetch(lambda r,timeout: Reply(self.data) if isinstance(r,str) else Reply(b"xxx",interval))
            self.assertEqual(self.out.read_bytes(),self.data)

    def test_reject_corrupt_download(self):
        with self.assertRaises(RuntimeError):
            self.fetch(lambda r,timeout: Reply(b"malformed"))
        self.assertFalse(self.out.exists())

    def test_final_checksum_is_required(self):
        self.meta["sha256"]="0"*64
        with self.assertRaises(RuntimeError):
            self.fetch(lambda r,timeout: Reply(self.data))
        self.assertFalse(self.out.exists())


class IncrementTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()/"old"
        self.new=self.root.with_name("new")
        self.bundle=self.root.with_name("test.pyz")
        (self.root/"web/locales").mkdir(parents=True)
        (self.root/"app.py").write_text("# initial")
        (self.root/"web/app.js").write_text("old")
        shutil.copytree(self.root,self.new)
        (self.new/"web/app.js").write_text("changed")
        (self.new/".local").mkdir()
        (self.new/".local/private").write_text("must not ship")
        self.events=[]

    def build(self):
        increment.build(self.root,self.new,self.bundle)

    def apply(self,mode="apply"):
        increment.apply(self.root,self.bundle,mode,lambda r:self.events.append)

    def test_static_repeat_rollback(self):
        self.build()
        with zipfile.ZipFile(self.bundle) as archive:
            self.assertEqual(set(archive.namelist()),{"__main__.py","manifest.json","code/web/app.js"})
        self.apply("plan")
        self.assertFalse(self.events)
        self.apply()
        self.apply()
        self.assertEqual(self.events,[set(),set()])
        self.assertEqual((self.root/"web/app.js").read_text(),"changed")
        self.apply("rollback")
        self.assertEqual((self.root/"web/app.js").read_text(),"old")
        self.assertFalse(list((self.root/".local/updates").glob("*/.reload-pending")))

    def test_service_failure_restores_all(self):
        (self.new/"app.py").write_text("# after")
        self.build()
        def reload(services):
            self.events.append(services)
            if len(self.events)==2:raise RuntimeError("unhealthy")
        with self.assertRaises(RuntimeError):
            increment.apply(self.root,self.bundle,"apply",lambda root:reload)
        self.assertEqual(self.events,[set(),{"web"},{"web"}])
        self.assertEqual((self.root/"web/app.js").read_text(),"old")
        self.assertEqual((self.root/"app.py").read_text(),"# initial")
        self.assertFalse(list((self.root/".local/updates").glob("*/.reload-pending")))

    def test_local_changes_preserved(self):
        self.build()
        (self.root/"web/app.js").write_text("local")
        with self.assertRaises(ValueError):self.apply()
        self.assertFalse(self.events)

    def test_refuse_dependency_change(self):
        (self.new/"compose.yaml").write_text("changed")
        with self.assertRaises(ValueError):self.build()
        self.assertFalse(self.bundle.exists())

    def test_initial_cache_change(self):
        (self.root/"app.py").write_text("@lru_cache(maxsize=12)")
        (self.new/"app.py").write_text("@lru_cache(maxsize=12)")
        self.build()
        self.apply()
        self.assertEqual(self.events,[set(),{"web"}])

    def test_changed_dependencies_at_destination(self):
        self.build()
        (self.root/"compose.yaml").write_text("unexpected")
        with self.assertRaises(ValueError):self.apply()
        self.assertFalse(self.events)

    def test_outside_scope(self):
        for path in ["../app.py","web/../../ops/engine.py",".local/password","web/.env","ops/board.py"]:
            with self.assertRaises(ValueError):increment.targets(path)
