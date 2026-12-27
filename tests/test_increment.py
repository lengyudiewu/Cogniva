"""Isolated incremental package checks, with a local reload recorder."""
import io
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

    def test_migration_delta_and_rollback(self):
        changes=["ops/migration"+suffix+".py" for suffix in ("","_local","_safe","_ov")]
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
