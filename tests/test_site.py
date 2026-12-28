"""Public site setup requires a direct DNS record and a trusted local TLS handshake."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ops'))
import public_site as site

class SiteTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env=patch.multiple(site,ROOT=Path(temp.name),ENABLED=True,BASE="1.1.1.1")
        env.start()
        self.addCleanup(env.stop)

    def test_no_unchecked_hosts(self):
        for name in ("localhost","127.0.0.1","*.example.org","-local.test","test\nexample.test","a.test:80","https://a.test","x.y/path","u@a.test"):
            with self.assertRaisesRegex(site.Problem,"domain_invalid"):site.apply(name)
        self.assertFalse(site.authorized("unknown.test"))
        with patch.object(site,"resolve",side_effect=[{"1.1.1.1"},{"2.2.2.2"}]):
            with self.assertRaisesRegex(site.Problem,"domain_dns"):site.apply("wrong.test")

    def test_tls_check_before_switch(self):
        def confirm(name):
            self.assertTrue(site.authorized(name))
            self.assertFalse(site.authorized("other.test"))
            self.assertEqual(site.active(),"")
        with patch.object(site,"resolve",return_value={"1.1.1.1"}):
            with patch.object(site,"verify",side_effect=confirm):
                self.assertEqual(site.apply(" Example.test ")["domain"],"example.test")
            with patch.object(site,"verify",side_effect=OSError):
                with self.assertRaisesRegex(site.Problem,"domain_tls"):site.apply("new.test")
            self.assertEqual(site.active(),"example.test")
            self.assertFalse(site.authorized("new.test"))
            self.assertTrue(site.authorized("1.1.1.1"))

    def test_domain_install_uses_origin_without_binding(self):
        with patch.object(site,"BASE","workspace.test"):
            self.assertEqual(site.status(),dict(address="workspace.test",domain="workspace.test",https=True,
                origin="https://workspace.test",ipOrigin="https://workspace.test",httpPort=80,httpsPort=443))
            self.assertTrue(site.authorized("workspace.test"))
            self.assertFalse(site.authorized("unknown.test"))
            self.assertFalse((site.ROOT/"domain").exists())
            with patch.object(site,"ENABLED",False):
                self.assertIsNone(site.status())
                self.assertFalse(site.authorized("workspace.test"))
                self.assertEqual(site.active(),"")

    def test_domain_override_and_removal(self):
        with patch.object(site,"BASE","workspace.test"), patch.object(site,"resolve",return_value={"1.1.1.1"}):
            with patch.object(site,"verify",side_effect=OSError):
                with self.assertRaisesRegex(site.Problem,"domain_tls"):site.apply("other.test")
            self.assertEqual(site.active(),"workspace.test")
            with patch.object(site,"verify") as verify:
                self.assertEqual(site.apply("Other.test")["domain"],"other.test")
                verify.assert_called_once_with("other.test")
            self.assertTrue(site.authorized("workspace.test"))
            self.assertTrue(site.authorized("other.test"))
            (site.ROOT/"domain").unlink()
            self.assertEqual(site.active(),"workspace.test")
            self.assertFalse(site.authorized("other.test"))

    def test_ip_install_keeps_empty_domain(self):
        self.assertEqual(site.status(),dict(address="1.1.1.1",domain="",https=True,
            origin="https://1.1.1.1",ipOrigin="https://1.1.1.1",httpPort=80,httpsPort=443))
        (site.ROOT/"domain").write_text("invalid")
        self.assertEqual(site.active(),"")
