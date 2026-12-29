"""Isolated incremental package checks, with a local reload recorder."""
import io,json,os
import subprocess
from unittest.mock import patch
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ops"))
import increment


class Increment(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name).resolve()
        self.old,self.new,self.out=root/"old",root/"new",root/"update.pyz"
        for base in (self.old,self.new):
            (base/"web/locales").mkdir(parents=True)
            (base/"ops/wheels").mkdir(parents=True)
            (base/"app.py").write_text("pass")
            (base/"ops/wheels/qrcode-test.whl").write_bytes(b"fixture")
        self.enterContext(redirect_stdout(io.StringIO()))

    def test_unverified_port_prevents_reload(self):
        (self.old/".access-ports").touch()
        with self.assertRaisesRegex(ValueError,"端口"):increment.docker(self.old)

    def test_saved_https_port_without_port_fields(self):
        (self.old/".local").mkdir()
        (self.old/".local/instance.json").write_text(json.dumps(
            dict(project="preview",port="18231",origin="https://desk.example:8443")))
        with patch.dict(os.environ,DOCKER_HOST="",DOCKER_CONTEXT=""), \
             patch.object(increment.subprocess,"check_output",side_effect=["unix:///fixture",str(self.old)]):
            increment.docker(self.old)
            self.assertEqual(os.environ["COGNIVA_HTTPS_PORT"],"8443")

    def test_install_view_and_locker_consumers(self):
        for name,expected in [("ops/install_view.py",set()),("ops/locker.py",{"web","assistant","archive-import"}),
                              ("ops/meter.py",{"web","assistant"})]:
            with self.subTest(name=name):
                (self.old/name).write_text("v=1")
                (self.new/name).write_text("v=2")
                out=self.out.with_name(Path(name).stem+".pyz")
                increment.build(self.old,self.new,out)
                calls=[]
                for mode,version in (("apply",2),("rollback",1)):
                    increment.apply(self.old,out,mode,connect=lambda root:calls.append)
                    self.assertEqual(calls[-1],expected)
                    self.assertEqual((self.old/name).read_text(),"v="+str(version))
                (self.new/name).write_text("v=1")

    def test_migration_delta_and_rollback(self):
        changes=["ops/migration"+suffix+".py" for suffix in ("","_local","_resources","_safe","_ov")]
        for name in changes:
            (self.old/name).write_text("version=1")
            (self.new/name).write_text("version=2")
        increment.build(self.old,self.new,self.out)
        calls=[]
        for mode,version in (("apply",2),("rollback",1)):
            increment.apply(self.old,self.out,mode,connect=lambda root:calls.append)
            self.assertEqual(calls[-1],{"web"})
            for name in changes:
                self.assertEqual((self.old/name).read_text(),"version="+str(version))

    def test_old_incomplete_staging_does_not_block_retry_or_rollback(self):
        (self.new/"app.py").write_text("updated=True")
        increment.build(self.old,self.new,self.out)
        residue=self.old/"app.py.cogniva-part"
        residue.write_text("incomplete")
        calls=[]
        for mode,source in (("apply","updated=True"),("rollback","pass")):
            increment.apply(self.old,self.out,mode,connect=lambda root:calls.append)
            self.assertEqual((self.old/"app.py").read_text(),source)
            self.assertEqual(residue.read_text(),"incomplete")
        self.assertEqual(calls,[set(),{"web"},set(),{"web"}])

    def test_interrupted_first_backup_leaves_no_truncated_original(self):
        (self.new/"app.py").write_text("updated=True")
        increment.build(self.old,self.new,self.out)
        updates=self.old/".local"/"updates"
        calls=[]
        connect=lambda root:calls.append
        open_file=io.open

        def open_with_failed_backup_write(path,mode="r",*args,**kwargs):
            handle=open_file(path,mode,*args,**kwargs)
            if mode in ("xb","w+b") and Path(path).is_relative_to(updates):
                write=handle.write

                def interrupted(data):
                    write(data[:3])
                    handle.flush()
                    raise OSError("backup write interrupted")

                handle.write=interrupted
            return handle

        with patch.object(io,"open",side_effect=open_with_failed_backup_write):
            with self.assertRaisesRegex(OSError,"backup write interrupted"):
                increment.apply(self.old,self.out,"apply",connect=connect)
        self.assertEqual((self.old/"app.py").read_text(),"pass")
        self.assertEqual(list(updates.glob("*/app.py")),[])
        self.assertEqual(calls,[set()])

        increment.apply(self.old,self.out,"apply",connect=connect)
        backup,=updates.glob("*/app.py")
        self.assertEqual(backup.read_text(),"pass")
        self.assertEqual((self.old/"app.py").read_text(),"updated=True")
        increment.apply(self.old,self.out,"rollback",connect=connect)
        self.assertEqual((self.old/"app.py").read_text(),"pass")

        backup.write_bytes(b"pas")
        with self.assertRaisesRegex(ValueError,"备份校验失败"):
            increment.apply(self.old,self.out,"apply",connect=connect)
        self.assertEqual(backup.read_bytes(),b"pas")
        self.assertEqual((self.old/"app.py").read_text(),"pass")

    def test_resume_reload_when_all_files_already_match(self):
        (self.new/"app.py").write_text("updated=True")
        increment.build(self.old,self.new,self.out)
        for mode,source in (("apply","updated=True"),("rollback","pass")):
            with self.subTest(mode=mode):
                def interrupted(services):
                    if services:raise SystemExit("interrupted before reload")
                with self.assertRaises(SystemExit):
                    increment.apply(self.old,self.out,mode,connect=lambda root:interrupted)
                self.assertEqual((self.old/"app.py").read_text(),source)
                def unavailable(services):
                    self.assertEqual(services,{"web"})
                    raise RuntimeError("still offline")
                with self.assertRaisesRegex(RuntimeError,"still offline"):
                    increment.apply(self.old,self.out,mode,connect=lambda root:unavailable)
                calls=[]
                increment.apply(self.old,self.out,mode,connect=lambda root:calls.append)
                self.assertEqual(calls,[{"web"}])
                increment.apply(self.old,self.out,mode,connect=lambda root:calls.append)
                self.assertEqual(calls,[{"web"}])

    def test_rollback_when_interrupted_apply_cannot_start_services(self):
        (self.new/"app.py").write_text("updated=True")
        increment.build(self.old,self.new,self.out)
        def interrupted(services):
            if services:raise SystemExit("interrupted before reload")
        with self.assertRaises(SystemExit):
            increment.apply(self.old,self.out,"apply",connect=lambda root:interrupted)
        self.assertEqual((self.old/"app.py").read_text(),"updated=True")
        calls=[]
        for _ in range(2):
            increment.apply(self.old,self.out,"rollback",connect=lambda root:calls.append)
        self.assertEqual(calls,[{"web"}])
        self.assertEqual((self.old/"app.py").read_text(),"pass")

    def test_codex_memory_delta_includes_lazy_web_import(self):
        name="ops/codex_memory.py"
        app="def memory_version():\n    from ops.codex_memory import version\n    return version\n"
        for with_app in (False,True):
            with self.subTest(with_app=with_app):
                out=self.out.with_name(f"memory-{with_app}.pyz")
                (self.old/"app.py").write_text("pass" if with_app else app)
                (self.new/"app.py").write_text(app)
                if with_app:(self.old/name).unlink()
                else:(self.old/name).write_text("version=1")
                (self.new/name).write_text("version=2")
                increment.build(self.old,self.new,out)
                with ZipFile(out) as archive:
                    manifest=json.loads(archive.read("manifest.json"))
                    self.assertEqual(set(manifest["files"]),{name,"app.py"} if with_app else {name})
                calls=[]
                increment.apply(self.old,out,"apply",connect=lambda root:calls.append)
                self.assertEqual(calls[-1],{"web"})
                subprocess.run([sys.executable,"-IB","-c",
                                "import sys; sys.path.insert(0, '.'); import app; assert app.memory_version() == 2"],
                               cwd=self.old,check=True)
                increment.apply(self.old,out,"rollback",connect=lambda root:calls.append)
                self.assertEqual(calls[-1],{"web"})
                if with_app:self.assertFalse((self.old/name).exists())
                else:self.assertEqual((self.old/name).read_text(),"version=1")

    def test_unassigned_python_requires_release_only_if_changed(self):
        name="ops/review_fixture.py"
        (self.new/"app.py").write_text("from ops.review_fixture import fixture\n")
        (self.new/name).write_text("fixture = 1\n")
        with self.assertRaisesRegex(ValueError,"正式升级.*ops/review_fixture.py"):
            increment.build(self.old,self.new,self.out)
        self.assertFalse(self.out.exists())

        (self.old/name).write_text("fixture = 1\n")
        (self.new/"ops/increment.py").write_text("# Builder only")
        increment.build(self.old,self.new,self.out)
        with ZipFile(self.out) as archive:
            manifest=json.loads(archive.read("manifest.json"))
            self.assertEqual(set(manifest["files"]),{"app.py"})
            self.assertNotIn(name,manifest["base"])
        increment.apply(self.old,self.out,"plan")

    def test_nested_wheel_requires_release(self):
        (self.new/"app.py").write_text("updated=True")
        (self.new/"ops/wheels/qrcode-test.whl").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"qrcode-test"):
            increment.build(self.old,self.new,self.out)
        self.assertFalse(self.out.exists())

    def test_tls_import_changes_require_release(self):
        (self.new/"app.py").write_text("updated=True")
        for i,(old,new) in enumerate(((None,"first"),("first","second"),("first",None))):
            with self.subTest(old=old,new=new):
                out=self.out.with_name(f"tls-{i}.pyz")
                for base,text in ((self.old,old),(self.new,new)):
                    path=base/"ops/tls_import.py"
                    if text is None:path.unlink(missing_ok=True)
                    else:path.write_text(text)
                with self.assertRaisesRegex(ValueError,"ops/tls_import"):
                    increment.build(self.old,self.new,out)
                self.assertFalse(out.exists())

    def test_tls_import_is_checked_without_shipping_it(self):
        name="ops/tls_import.py"
        for base in (self.old,self.new):
            (base/name).write_text("fixture")
        (self.new/"app.py").write_text("updated=True")
        increment.build(self.old,self.new,self.out)
        with ZipFile(self.out) as archive:
            self.assertNotIn("code/"+name,archive.namelist())
        increment.apply(self.old,self.out,"plan")
        (self.old/name).write_text("local_change")
        for mode in ("plan","apply","rollback"):
            with self.assertRaisesRegex(ValueError,"ops/tls_import"):
                increment.apply(self.old,self.out,mode,connect=lambda root:self.fail("unexpected reload"))
        self.assertEqual((self.old/"app.py").read_text(),"pass")
