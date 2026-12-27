"""Local synthetic chain. No live CA, service, Docker or user material."""
import builtins
import io
import json
import os
from pathlib import Path
import secrets, shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ops"))
import tls_import as tls

IP = "192.0.2.8"
DNS = "site.example"
EXE = shutil.which("openssl")


@unittest.skipUnless(EXE, "OpenSSL is required for local certificate tests")
class Import(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.work = Path(folder.name)
        cls.password = secrets.token_urlsafe()

        def cmd(*args, data=b""):
            result = subprocess.run([EXE, *args], cwd=cls.work, input=data, capture_output=True)
            if result.returncode:
                raise RuntimeError("Synthetic certificate fixture failed: " + args[0])

        def req(name, *extra):
            cmd("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                "-subj", "/CN=" + name, "-keyout", name + ".key", "-out", name + ".req", *extra)

        req("root", "-x509", "-days", "5", "-addext", "basicConstraints=critical,CA:TRUE")
        req("inter", "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        cmd("x509", "-req", "-in", "inter.req", "-CA", "root.req", "-CAkey", "root.key",
            "-copy_extensions", "copy", "-days", "3", "-out", "inter.crt")
        for name, san, days in [("ip", "IP:" + IP, 2), ("dns", "DNS:" + DNS, 2), ("old", "IP:" + IP, 1)]:
            req(name, "-addext", "subjectAltName=" + san, "-addext", "extendedKeyUsage=serverAuth")
            cmd("x509", "-req", "-in", name + ".req", "-CA", "inter.crt", "-CAkey", "inter.key",
                "-copy_extensions", "copy", "-days", str(days), "-out", name + ".crt")
            (cls.work / (name + ".pem")).write_bytes((cls.work / (name + ".crt")).read_bytes()
                                                   + (cls.work / "inter.crt").read_bytes())
        cmd("pkey", "-in", "dns.key", "-aes256", "-passout", "stdin", "-out", "locked.key",
            data=cls.password.encode() + b"\n")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work)))
        self.enterContext(patch.object(tls, "OPENSSL", EXE))
        self.enterContext(patch.object(tls.getpass, "getpass", return_value=self.password))
        openssl = tls.openssl

        def offline(data, message, *args):
            if args[0] == "verify":
                args = (*args, "-trusted", str(self.work / "root.req"), "-attime", str(int(time.time()) + 129600))
            self.assertNotIn(self.password, " ".join(args))
            return openssl(data, message, *args)

        self.enterContext(patch.object(tls, "openssl", offline))

    def call(self, *answers, host=IP):
        it = iter(str(v) for v in answers)
        return tls.restore(self.root, host, lambda prompt: next(it))

    def pem(self):
        return ["2", DNS, self.work / "ip.pem", self.work / "ip.key",
                self.work / "dns.pem", self.work / "locked.key"]

    def triple(self, host):
        folder = self.root / "caddy/certificates" / tls.ISSUER / host
        return [folder / (host + suffix) for suffix in (".crt", ".key", ".json")]

    def directory_cli(self, source, host=DNS, expected=0, encrypted=False):
        argv = ["tls_import.py", "--directory", str(source), "--host", host, "--root", str(self.root)]
        original = builtins.open

        def no_terminal(path, *args, **kwargs):
            self.assertNotEqual(path, "/dev/tty")
            return original(path, *args, **kwargs)

        output = io.StringIO()
        with patch.object(sys, "argv", argv), patch.object(sys, "stdin", None), \
             patch.object(sys, "stdout", output), patch.object(sys, "stderr", output), \
             patch("builtins.open", no_terminal), patch.object(tls.getpass, "getpass", return_value=self.password) as prompt:
            self.assertEqual(tls.main(), expected)
            self.assertEqual(prompt.call_count, int(encrypted))
        if expected == 0:
            self.assertEqual(output.getvalue(), "")
        self.assertNotIn(self.password, output.getvalue())
        self.assertNotIn("PRIVATE KEY", output.getvalue())
        self.assertNotIn(str(source), output.getvalue())

    def test_directory_pem_without_tty(self):
        source = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work)))
        shutil.copyfile(self.work / "dns.pem", source / "fullchain.pem")
        self.directory_cli(source, expected=1)
        shutil.copyfile(self.work / "ip.key", source / "privkey.pem")
        self.directory_cli(source, expected=1)
        shutil.copyfile(self.work / "dns.key", source / "privkey.pem")
        for wrong in (IP, "another.example", "../escape", ""):
            self.directory_cli(source, wrong, expected=1)
        self.assertFalse(any(self.root.iterdir()))
        self.directory_cli(source, DNS.upper())
        crt, key, meta = self.triple(DNS)
        self.assertEqual(crt.read_bytes(), (source / "fullchain.pem").read_bytes())
        self.assertEqual(json.loads(meta.read_bytes())["sans"], [DNS])
        stamp = key.stat().st_mtime_ns
        self.directory_cli(source)
        self.assertEqual(key.stat().st_mtime_ns, stamp)
        meta.write_bytes(b"{}")
        self.directory_cli(source, expected=1)
        self.assertEqual(meta.read_bytes(), b"{}")

    def test_directory_encrypted_key(self):
        source = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work)))
        shutil.copyfile(self.work / "dns.pem", source / "fullchain.pem")
        shutil.copyfile(self.work / "locked.key", source / "privkey.pem")
        with patch.object(tls.getpass, "getpass", side_effect=tls.getpass.GetPassWarning), \
                self.assertRaises(tls.getpass.GetPassWarning):
            tls.restore(self.root, DNS, directory=source)
        self.assertFalse(any(self.root.iterdir()))
        self.directory_cli(source, encrypted=True)
        self.assertNotIn(b"ENCRYPTED", self.triple(DNS)[1].read_bytes())

    def test_directory_from_dual_site_10(self):
        self.call(*self.pem())
        users = Path("caddy/acme") / tls.ISSUER / "users"
        for num, host, account in [(1, IP, "old"), (2, DNS, "default")]:
            uri = f"https://acme-v02.api.letsencrypt.org/acme/acct/{num}"
            self.triple(host)[2].write_text(json.dumps(dict(sans=[host], issuer_data=dict(account=uri))))
            folder = self.root / users / account
            folder.mkdir(parents=True)
            (folder / (account + ".json")).write_text(json.dumps(dict(status="valid", location=uri)))
            shutil.copyfile(self.work / "ip.key", folder / (account + ".key"))
        self.triple(IP)[1].write_bytes(b"not a key")
        source = self.root
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work)))
        self.directory_cli(source)
        self.directory_cli(source / "caddy")
        self.assertEqual([p.name for p in (self.root / users).iterdir()], ["default"])
        self.assertEqual([p.name for p in (self.root / "caddy/certificates" / tls.ISSUER).iterdir()], [DNS])
        self.assertTrue((self.root / users / "default/default.key").is_file())
        self.assertEqual(self.triple(DNS)[2].read_bytes(), (source / self.triple(DNS)[2].relative_to(self.root)).read_bytes())
        self.directory_cli(source, "another.example", expected=1)
        # An explicitly matching native record must validate, even with a PEM pair alongside it.
        shutil.copyfile(self.work / "dns.pem", source / "fullchain.pem")
        shutil.copyfile(self.work / "dns.key", source / "privkey.pem")
        (source / self.triple(DNS)[2].relative_to(self.root)).write_text(json.dumps(dict(sans=[IP])))
        self.directory_cli(source, expected=1)

    def test_pem_retry_and_no_overwrite(self):
        self.assertEqual(self.call(*self.pem()), 2)
        for host in (IP, DNS):
            crt, key, meta = self.triple(host)
            self.assertTrue(crt.is_file())
            self.assertNotIn(b"ENCRYPTED", key.read_bytes())
            self.assertEqual(json.loads(meta.read_bytes())["sans"], [host])
            if os.name != "nt":
                self.assertEqual(key.stat().st_mode & 0o777, 0o600)
        stamp = key.stat().st_mtime_ns
        self.assertEqual(self.call(*self.pem()), 2)
        self.assertEqual(key.stat().st_mtime_ns, stamp)
        meta.write_bytes(b"{}")
        with self.assertRaises(tls.Problem):
            self.call(*self.pem())
        self.assertEqual(meta.read_bytes(), b"{}")

    def test_native_with_linked_account_only(self):
        self.call(*self.pem())
        uri = "https://acme-v02.api.letsencrypt.org/acme/acct/123"
        meta = self.triple(IP)[2]
        meta.write_text(json.dumps(dict(sans=[IP], issuer_data=dict(account=uri))))
        users = self.root / "caddy/acme" / tls.ISSUER / "users"
        for name in ["default", "other"]:
            folder = users / name
            folder.mkdir(parents=True)
            location = uri if name == "default" else uri + "4"
            (folder / (name + ".json")).write_text(json.dumps(dict(status="valid", location=location)))
            (folder / (name + ".key")).write_bytes((self.work / "ip.key").read_bytes())
        source = self.root
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work)))
        with patch.object(tls, "DEFAULT", source):
            self.assertEqual(self.call("", "", ""), 2)
        self.assertEqual(self.call("", source / "caddy", ""), 2)
        self.assertEqual(self.triple(IP)[2].read_bytes(), meta.read_bytes())
        self.assertTrue((self.root / users.relative_to(source) / "default/default.key").is_file())
        self.assertFalse((self.root / users.relative_to(source) / "other").exists())
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work)))
        self.assertEqual(self.call("1", source, "-"), 1)
        self.assertFalse(self.triple(DNS)[0].exists())
        meta.write_text(json.dumps(dict(sans=[DNS])))
        with self.assertRaises(tls.Problem):
            self.call("1", source, "-")

    def test_invalid_inputs_leave_volume_empty(self):
        for cert, key in [("ip.crt", "ip.key"), ("dns.pem", "dns.key"), ("ip.pem", "dns.key"),
                          ("old.pem", "old.key"), ("ip.key", "ip.pem")]:
            with self.subTest(cert=cert, key=key), self.assertRaises(tls.Problem):
                self.call("2", "", self.work / cert, self.work / key)
            self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(tls.Problem):
            self.call(*self.pem()[:-1], self.work / "ip.key")
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(tls.Problem):
            self.call("2", "../../escape")
        with self.assertRaises(tls.Problem):
            self.call("2", DNS, "", *self.pem()[-2:], "yes")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_explicit_ip_reissue_and_domain_only(self):
        self.assertEqual(self.call("2", DNS, self.work / "old.pem", self.work / "old.key",
                                   *self.pem()[-2:], "APPLY-IP"), 1)
        self.assertFalse(self.triple(IP)[0].exists())
        self.assertEqual(self.call("2", *self.pem()[-2:], host=DNS), 1)
        source = self.root
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work)))
        with self.assertRaises(tls.Problem):
            self.call("1", source, "", "")
        self.assertFalse(any(self.root.iterdir()))
        self.assertEqual(self.call("1", source, "", "APPLY-IP"), 1)

    def test_multiple_domains_and_unrelated_files(self):
        self.call(*self.pem())
        for path in self.triple("another.example"):
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"unused")
        source = self.root
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work)))
        self.assertEqual(self.call("1", source, ""), 1)
        self.assertFalse(self.triple(DNS)[0].exists())
        (self.root / "caddy/foreign").write_bytes(b"keep")
        with self.assertRaises(tls.Problem):
            self.call("1", source, "-")
        self.assertEqual((self.root / "caddy/foreign").read_bytes(), b"keep")

    def test_real_argument_and_terminal_flow(self):
        original = builtins.open
        output = io.StringIO()
        with patch.object(sys, "argv", ["tls_import.py", "--root", str(self.root), "--host", IP]):
            for answers, expected in [(self.pem(), 0), (self.pem(), 0), (["2", DNS, "cancel"], 1)]:
                def terminal(name, mode="r", **kw):
                    if name != "/dev/tty":
                        return original(name, mode, **kw)
                    return io.StringIO("\n".join(map(str, answers)) + "\n" if mode == "r" else "")
                with patch("builtins.open", terminal), patch.object(sys, "stderr", output):
                    self.assertEqual(tls.main(), expected)
        self.assertNotIn(self.password, output.getvalue())
        self.assertNotIn("PRIVATE KEY", output.getvalue())

    def test_wrong_password_and_unsafe_links(self):
        with patch.object(tls.getpass, "getpass", return_value=secrets.token_urlsafe()):
            with self.assertRaises(tls.Problem):
                self.call("2", *self.pem()[-2:], host=DNS)
        self.assertEqual(list(self.root.iterdir()), [])
        with patch.object(tls, "DEFAULT", self.work / "missing"), self.assertRaises(tls.Problem):
            self.call("1", "")
        with tempfile.TemporaryDirectory(dir=self.work) as folder:
            link = Path(folder) / "copy"
            os.link(self.work / "ip.key", link)
            with self.assertRaises(tls.Problem):
                self.call("2", "", self.work / "ip.pem", link)
        self.assertEqual(list(self.root.iterdir()), [])
        if os.name == "posix":
            self.call(*self.pem())
            self.triple(IP)[1].chmod(0o644)
            with self.assertRaises(tls.Problem):
                self.call(*self.pem())


if __name__ == "__main__":
    os.umask(0o077)
    unittest.main()
