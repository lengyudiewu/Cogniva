"""Local synthetic chain. No live CA, service, Docker or user material."""
import base64
import io
import json
from pathlib import Path
import secrets, shutil
import socket
import ssl
import subprocess
import threading
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ops"))
import tls_import as tls
import https_setup as worker
import public_site as site
sys.path.insert(0, str(ROOT))
import app

IP = "192.0.2.8"
DNS = "site.example"
EXE = shutil.which("openssl")


class Reload(unittest.TestCase):
    def test_stable_manual_tags_after_adaptation(self):
        self.enterContext(patch.object(worker,"TEMPLATE",ROOT/"Caddyfile"))
        post = self.enterContext(patch.object(worker,"caddy_post"))
        def reload(names, primary):
            files, policies = [], []
            for i,name in enumerate(names):
                tag = "cert" + str(i)
                files.append(dict(certificate=f"/data/custom/{name}/chain.crt", tags=[tag]))
                policies.append(dict(match=dict(sni=["", IP] if name==IP else [name]),
                                     certificate_selection=dict(any_tag=[tag])))
            policies.append(dict(default_sni=IP))
            servers = dict(plain={}, secure=dict(tls_connection_policies=policies))
            apps = dict(http=dict(servers=servers),tls=dict(certificates=dict(load_files=files)))
            post.side_effect = [json.dumps(dict(result=dict(apps=apps),warnings=[])).encode(), b""]
            worker.reload_caddy("",primary)
            adapt,load = post.call_args_list[-2:]
            self.assertEqual(adapt.args[::2],("/adapt","text/caddyfile"))
            self.assertIn(b"import /data/custom/*.caddy" if primary=="ip" else b"import /data/custom/*.ip",
                          adapt.args[1])
            self.assertEqual(load.args[::2],("/load","application/json"))
            result = json.loads(load.args[1])["apps"]
            actual = result["http"]["servers"]["secure"]["tls_connection_policies"]
            self.assertEqual(actual[-1],dict(default_sni=IP))
            mapping = {}
            for item,policy in zip(result["tls"]["certificates"]["load_files"],actual):
                name = policy["match"]["sni"][-1]
                self.assertEqual(item["certificate"],f"/data/custom/{name}/chain.crt")
                self.assertEqual(item["tags"],policy["certificate_selection"]["any_tag"])
                mapping[name] = item["tags"][0]
            return mapping
        dns = reload([DNS],False)
        dual = reload([IP,DNS],"ip")
        self.assertEqual(dual[DNS],dns[DNS])
        self.assertNotEqual(dual[DNS],dual[IP])
        self.assertNotIn(dual[IP],("cert0","cert1"))
        self.assertEqual(dual,reload([DNS,IP],False))
        self.assertEqual(reload([IP],False)[IP],dual[IP])
        self.assertEqual(reload([],"ip"),{})

    def test_adapt_failure_never_loads(self):
        with patch.object(worker,"TEMPLATE",ROOT/"Caddyfile"), \
             patch.object(worker,"caddy_post",return_value=b'{"warnings":[]}') as post:
            with self.assertRaisesRegex(tls.Problem,"domain_tls"):
                worker.reload_caddy("","ip")
            self.assertEqual(post.call_count,1)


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
        for name, san, days in [("ip", "IP:" + IP, 2), ("renew", "IP:" + IP, 2), ("dns", "DNS:" + DNS, 2), ("old", "DNS:" + DNS, 1), ("next", "DNS:next.example", 2)]:
            req(name, "-addext", "subjectAltName=" + san, "-addext", "extendedKeyUsage=serverAuth")
            cmd("x509", "-req", "-in", name + ".req", "-CA", "inter.crt", "-CAkey", "inter.key",
                "-copy_extensions", "copy", "-days", str(days), "-out", name + ".crt")
            (cls.work / (name + ".pem")).write_bytes((cls.work / (name + ".crt")).read_bytes()
                                                   + (cls.work / "inter.crt").read_bytes())
        cmd("pkey", "-in", "dns.key", "-aes256", "-passout", "stdin", "-out", "locked.key",
            data=cls.password.encode() + b"\n")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work)))
        self.enterContext(patch.multiple(worker, CUSTOM=self.root, MANAGED=self.root / "managed", BASE=IP, SITE=self.root/"domain"))
        self.enterContext(patch.object(tls, "OPENSSL", EXE))
        original = tls.run

        def offline(data, *args, **kwargs):
            if args[0] == "verify":
                args = (*args, "-trusted", str(self.work / "root.req"), "-attime", str(int(time.time()) + 129600))
            self.assertNotIn(self.password, " ".join(args))
            return original(data, *args, **kwargs)

        self.enterContext(patch.object(tls, "run", offline))
        self.chain = self.read("dns.pem")
        self.key = self.read("dns.key")
        self.digest = tls.fingerprint(self.chain)

    def read(self, file):
        return (self.work / file).read_bytes()

    def test_round_trip(self):
        for fmt in ("pem", "pair", "pfx", "p12"):
            with self.subTest(fmt=fmt):
                password = self.password if fmt == "pfx" else ""
                blobs = [base64.b64decode(v) for v in tls.export(self.chain, self.key, fmt, password).values()]
                if password:
                    for wrong in ("", "wrong"):
                        with self.assertRaisesRegex(tls.Problem, "cert_password"):
                            tls.normalize(DNS, blobs, wrong)
                chain, key = tls.normalize(DNS, blobs, password)
                self.assertEqual(chain, self.chain)
                self.assertEqual(key, self.key)
        for fmt in ("crt", "cer"):
            data = base64.b64decode(tls.export(self.chain, self.key, fmt, "")[fmt])
            self.assertNotIn(b"PRIVATE", data)
            with self.assertRaisesRegex(tls.Problem, "cert_missing"):
                tls.normalize(DNS, [data], "")

    def test_der_and_encrypted(self):
        der = tls.run(self.chain, "x509", "-outform", "DER")
        key = tls.run(self.key, "pkey", "-outform", "DER")
        for blob, password in [(key, ""), (self.read("locked.key"), self.password)]:
            chain, _ = tls.normalize(DNS, [self.read("inter.crt"), blob, der], password)
            self.assertEqual(chain, self.chain)
        with self.assertRaisesRegex(tls.Problem, "cert_password"):
            tls.normalize(DNS, [self.chain, self.read("locked.key")], "")
        pfx = tls.run(self.chain, "pkcs12", "-export", "-nokeys", "-passout", "pass:")
        with self.assertRaisesRegex(tls.Problem, "cert_missing"):
            tls.normalize(DNS, [pfx], "")

    def test_pkcs7_chain_and_private_key_encodings(self):
        intermediate = str(self.work / "inter.crt")
        der_key = tls.run(self.key, "pkey", "-outform", "DER")
        for kind in ("DER", "PEM"):
            with self.subTest(kind=kind):
                packed = tls.run(b"", "crl2pkcs7", "-nocrl", "-certfile", intermediate, "-outform", kind)
                files = [self.read("dns.crt"), packed, self.key, der_key]
                self.assertEqual(tls.normalize(DNS, files, ""), (self.chain, self.key))
                with self.assertRaisesRegex(tls.Problem, "cert_pair"):
                    tls.normalize(DNS, files + [self.read("ip.key")], "")

    def test_reject(self):
        for code, name, files in [
            ("cert_pair", DNS, [self.chain, self.read("ip.key")]),
            ("cert_verify", "other.example", [self.chain, self.key]),
            ("cert_verify", DNS, [self.read("old.pem"), self.read("old.key")]),
            ("cert_verify", DNS, [self.read("dns.crt"), self.key]),
            ("cert_verify", DNS, [self.read("ip.pem"), self.read("ip.key")]),
            ("cert_verify", IP, [self.chain, self.key]),
            ("cert_verify", "192.0.2.9", [self.read("ip.pem"), self.read("ip.key")]),
            ("domain_invalid", "192.0.2.999", [self.read("ip.pem"), self.read("ip.key")]),
            ("cert_format", DNS, [b"invalid"]),
            ("cert_format", DNS, [b"A" * (tls.LIMIT + 1)])]:
            with self.subTest(code=code, name=name), self.assertRaisesRegex(tls.Problem, code):
                tls.normalize(name, files, "")

    def request(self, action, digest=None, *, ack=True, name=DNS, **options):
        payload = dict(domain=name, action=action, **options)
        if action=="export":payload["digest"]=digest or self.digest
        data = json.dumps(payload).encode() + b"\n" + (digest or self.digest).encode() + b"\n"
        if ack:data += b"committed\n"
        class Client(io.BytesIO):
            def write(self, chunk):
                return len(chunk)
        return worker.handle(Client(data))

    def test_ip_formats(self):
        chain, key = self.read("ip.pem"), self.read("ip.key")
        for fmt in ("pem", "pair", "pfx", "p12", "crt", "cer"):
            with self.subTest(fmt=fmt):
                password = self.password if fmt in ("pfx", "p12") else ""
                files = [base64.b64decode(v) for v in tls.export(chain, key, fmt, password).values()]
                if fmt in ("crt", "cer"):
                    self.assertNotIn(b"PRIVATE", files[0])
                    files.append(key)
                if fmt == "cer":
                    files.append(self.read("inter.crt"))
                self.assertEqual(tls.normalize(IP, files, password), (chain, key))

    def handshake(self, name, cert, key):
        server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.num_tickets = 0
        server.load_cert_chain(str(cert), str(key))
        client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        client.load_verify_locations(str(self.work / "root.req"))
        a, b = socket.socketpair()
        a.settimeout(5)
        b.settimeout(5)
        def serve():
            with a, server.wrap_socket(a, server_side=True):
                pass
        thread = threading.Thread(target=serve)
        thread.start()
        try:
            with b, client.wrap_socket(b, server_hostname=name) as conn:
                return tls.fingerprint(ssl.DER_cert_to_PEM_cert(conn.getpeercert(True)).encode())
        finally:
            thread.join(6)
            self.assertFalse(thread.is_alive())

    def test_independent_ip_and_domain(self):
        for action in ("import", "auto", "info", "export"):
            with self.assertRaisesRegex(tls.Problem, "domain_invalid"):
                self.request(action, name="192.0.2.9")
        chain, key = self.read("ip.pem"), self.read("ip.key")
        digest = tls.fingerprint(chain)
        files = tls.export(chain, key, "pem", "")
        dns_files = tls.export(self.chain, self.key, "pem", "")
        self.enterContext(patch.object(worker, "TEMPLATE", ROOT / "Caddyfile"))
        reload = self.enterContext(patch.object(worker, "reload_caddy"))
        self.request("import", files=list(dns_files.values()))
        dns = worker.current()
        self.assertTrue(self.request("import", digest, name=IP, files=list(files.values()))["manual"])
        manual = worker.current(True)
        for name, slot, expected in ((IP, manual, digest), (DNS, dns, self.digest)):
            cert = Path(slot[0].split("tls ", 1)[1].split()[0])
            self.assertEqual(self.handshake(name, cert, cert.with_name("private.key")), expected)
        self.assertIn("import /data/custom/*.caddy", worker.configuration(*manual))
        self.assertIn("import /data/custom/*.ip", worker.configuration(*dns))
        self.assertEqual(self.request("export", digest, name=IP, format="pem")["files"], files)
        self.assertEqual(worker.current(), dns)
        # A trusted handshake with an old unmanaged leaf cannot confirm automatic issuance.
        with self.assertRaisesRegex(tls.Problem, "cert_unavailable"):
            self.request("auto", digest, name=IP)
        reload.assert_called_with(*manual)
        self.assertEqual(worker.current(True), manual)
        path = worker.MANAGED / "test-ca" / IP
        path.mkdir(parents=True)
        (path / (IP+".crt")).write_bytes(self.read("renew.pem"))
        (path / (IP+".key")).write_bytes(self.read("renew.key"))
        with self.assertRaisesRegex(tls.Problem, "cert_unavailable"):
            self.request("auto", digest, name=IP)
        self.assertEqual(worker.current(True), manual)
        renewed = self.handshake(IP, path / (IP+".crt"), path / (IP+".key"))
        self.assertNotEqual(renewed, digest)
        digest = renewed
        worker.SITE.write_text("http://" + IP + ":8880")
        with self.assertRaisesRegex(tls.Problem, "domain_tls"):
            self.request("auto", digest, name=IP, ack=False)
        self.assertEqual(worker.current(True), manual)
        worker.SITE.write_text("https://" + IP + ":8443")
        with self.assertRaisesRegex(tls.Problem, "domain_tls"):
            self.request("auto", digest, name=IP, ack=False)
        self.assertEqual((self.root / "site.ip").read_text(), worker.IP_AUTO)
        body = worker.configuration(*worker.current(True))
        self.assertIn("import ip-auto", body)
        self.assertIn("profile shortlived", body)
        self.assertIn("on_demand", body)
        self.assertNotIn("private.key", body)
        self.assertFalse(self.request("info", name=IP)["manual"])
        self.assertEqual(self.request("export", digest, name=IP, format="crt")["files"],
                         tls.export(self.read("renew.pem"), self.read("renew.key"), "crt", ""))
        self.assertEqual(self.request("export", format="pem")["files"], dns_files)

    def test_worker_rollback_reuse_and_renewal(self):
        files = list(tls.export(self.chain, self.key, "pem", "").values())
        with patch.object(worker, "reload_caddy") as reload:
            self.assertTrue(self.request("import", files=files)["manual"])
            old = worker.current()
            self.assertIn("https://" + DNS, old[0])
            with self.assertRaisesRegex(tls.Problem, "domain_tls"):
                self.request("import", "0"*64, files=files)
            self.assertEqual(worker.current(), old)
            reload.assert_called_with(*old)
            self.assertTrue(self.request("info")["manual"])
            self.assertEqual(self.request("export", format="pem")["files"]["pem"], files[0])
            path = worker.MANAGED / "test-ca" / DNS
            path.mkdir(parents=True)
            (path / (DNS+".crt")).write_bytes(self.chain)
            (path / (DNS+".key")).write_bytes(self.key)
            self.assertFalse(self.request("auto")["manual"])
            self.assertIn("https://"+DNS,worker.current()[0])
            self.assertNotIn("tls ",worker.current()[0])
            self.assertEqual(self.request("export", format="pem")["files"]["pem"], files[0])
            self.assertFalse(self.request("info")["manual"])

    def test_site_failure_and_lost_ack(self):
        name = "next.example"
        files = list(tls.export(self.chain, self.key, "pem", "").values())
        chain, key = self.read("next.pem"), self.read("next.key")
        new_files = list(tls.export(chain, key, "pem", "").values())
        path = worker.MANAGED / "test-ca" / name
        path.mkdir(parents=True)
        (path / (name+".crt")).write_bytes(chain)
        (path / (name+".key")).write_bytes(key)
        digest = tls.fingerprint(chain)
        with patch.object(worker, "reload_caddy") as reload:
            self.request("import", files=files)
            worker.SITE.write_text(DNS)
            old = worker.current()
            for method in ("auto", "import"):
                with self.assertRaisesRegex(tls.Problem, "domain_tls"):
                    self.request(method, digest, name=name, files=new_files, ack=False)
                reload.assert_called_with(*old)
                trial = reload.call_args_list[-2]
                with patch.object(worker, "TEMPLATE", ROOT / "Caddyfile"):
                    self.assertIn(old[0], worker.configuration(*trial.args, **trial.kwargs))
                self.assertEqual(worker.current(), old)
                self.assertEqual(self.request("export", format="pem")["files"]["pem"], files[0])
            # The site write succeeded, but the peer vanished before its final response.
            worker.SITE.write_text("https://" + name + ":8443")
            with self.assertRaisesRegex(tls.Problem, "domain_tls"):
                self.request("import", digest, name=name, files=new_files, ack=False)
            self.assertEqual(self.request("export", digest, name=name, format="pem")["files"]["pem"], new_files[0])
            self.assertFalse((self.root / "switch.json").exists())

    def test_restart_mid_switch(self):
        files = list(tls.export(self.chain, self.key, "pem", "").values())
        with patch.object(worker, "reload_caddy") as reload:
            self.request("import", files=files)
            old = worker.current()
            worker.SITE.write_text(DNS)
            journal = self.root / "switch.json"
            journal.write_text(json.dumps(["next.example", old, ["", False]]))
            worker.persist("", False)
            worker.recover()
            reload.assert_called_with(*old)
            self.assertEqual(self.request("export", format="pem")["files"]["pem"], files[0])
            self.assertFalse(journal.exists())

    def test_multiple_issuers_require_confirmed_leaf(self):
        for ca, leaf in (("first", "old"), ("second", "dns")):
            path = worker.MANAGED / ca / DNS
            path.mkdir(parents=True)
            (path / (DNS+".crt")).write_bytes(self.read(leaf+".pem"))
            (path / (DNS+".key")).write_bytes(self.read(leaf+".key"))
        with self.assertRaisesRegex(tls.Problem, "cert_unavailable"):
            self.request("info")
        chain, key, _ = worker.material(DNS, self.digest)
        self.assertEqual((chain, key), (self.chain, self.key))

    def test_on_demand_permission_handshake_backup_and_reinstall(self):
        # Use the WSGI ask route, real TLS and the worker protocol. Only the CA,
        # name resolution, Caddy cache and socket addresses are test fixtures.
        self.enterContext(patch.multiple(site, BASE="1.1.1.1", ENABLED=True, ROOT=self.root, API=self.root/"api.sock"))
        self.enterContext(patch.object(site, "resolve", return_value={"1.1.1.1"}))
        reload = self.enterContext(patch.object(worker, "reload_caddy"))
        transport = self.enterContext(patch.object(site, "socket"))
        trusted = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        trusted.load_verify_locations(str(self.work/"root.req"))
        self.enterContext(patch.object(ssl, "create_default_context", return_value=trusted))

        def ask(name):
            statuses = []
            env = dict(HTTP_HOST="web:8080", REQUEST_METHOD="GET", PATH_INFO="/internal/certificate",
                       QUERY_STRING="domain="+name)
            app.app(env, lambda code, headers: statuses.append(int(code.split()[0])))
            return statuses[0]

        threads, errors = [], []
        def pair(fn):
            client, server = socket.socketpair()
            client.settimeout(5)
            server.settimeout(5)
            self.addCleanup(client.close)
            def serve():
                try:fn(server)
                except Exception as exc:errors.append(exc)
            thread = threading.Thread(target=serve)
            threads.append(thread)
            thread.start()
            return client

        def channel():
            # Connect the actual public_site.exchange to serve_client without a Unix mount.
            client = pair(worker.serve_client)
            transport.socket.return_value.__enter__.return_value.makefile = client.makefile

        def handshake(address, timeout):
            self.assertEqual(address, ("ingress",443))
            self.assertEqual(ask(DNS), 200)
            self.assertEqual(ask(IP), 403)
            self.assertEqual(ask("unrelated.example"), 403)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.num_tickets = 0
            if reload.called and "tls " in reload.call_args.args[0]:
                chain = Path(reload.call_args.args[0].split("tls ",1)[1].split()[0])
                key = chain.with_name("private.key")
            else:
                chain, key = path/(DNS+".crt"), path/(DNS+".key")
            context.load_cert_chain(str(chain), str(key))
            def serve(sock):
                with sock, context.wrap_socket(sock, server_side=True):
                    pass
            return pair(serve)

        transport.create_connection.side_effect = handshake
        path = worker.MANAGED / "test-ca" / DNS
        path.mkdir(parents=True)
        (path / (DNS+".crt")).write_bytes(self.chain)
        (path / (DNS+".key")).write_bytes(self.key)
        self.assertEqual(ask(DNS), 403)
        channel()
        result = site.apply(DNS, {"mode":"auto"})
        self.assertFalse(result["certificate"]["manual"])
        self.assertEqual(site.active(), DNS)
        channel()
        backup = site.download({"domain":DNS})["files"]
        self.assertEqual(set(backup), {"pem"})
        # Empty site and ACME store: an imported PEM alone must suffice.
        fresh = self.root / "new"
        fresh.mkdir()
        with patch.multiple(site, ROOT=fresh), patch.multiple(worker, CUSTOM=fresh, MANAGED=fresh/"empty", SITE=fresh/"domain"):
            self.assertEqual(ask(DNS), 403)
            channel()
            restored = site.apply(DNS, {"mode":"import", "files":json.dumps([backup["pem"]])})
            self.assertTrue(restored["certificate"]["manual"])
            channel()
            self.assertEqual(site.download({"domain":DNS})["files"], backup)
        for thread in threads:
            thread.join(5)
            self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
