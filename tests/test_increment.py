"""Isolated incremental package checks, with a local reload recorder."""
import io,json,os
from unittest.mock import patch
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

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
        import zipfile
        name="ops/tls_import.py"
        for base in (self.old,self.new):
            (base/name).write_text("fixture")
        (self.new/"app.py").write_text("updated=True")
        increment.build(self.old,self.new,self.out)
        with zipfile.ZipFile(self.out) as archive:
            self.assertNotIn("code/"+name,archive.namelist())
        increment.apply(self.old,self.out,"plan")
        (self.old/name).write_text("local_change")
        for mode in ("plan","apply","rollback"):
            with self.assertRaisesRegex(ValueError,"ops/tls_import"):
                increment.apply(self.old,self.out,mode,connect=lambda root:self.fail("unexpected reload"))
        self.assertEqual((self.old/"app.py").read_text(),"pass")
