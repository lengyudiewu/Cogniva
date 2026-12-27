"""Offline tests. Real loopback HTTP only, fake DNS, fake tty and non-secret fixture files."""
import contextlib
import http.client
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ops"))
import https_setup as setup

HOST = "site.example"
LOOP = "127.0.0.1"


class TestHTTP(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.web = self.folder / "web"
        self.tls = self.folder / "private"
        self.web.mkdir()
        for file, _ in setup.ASSETS.values():
            (self.web / file).write_bytes(file.encode())
        self.resolve = Mock(return_value={LOOP})
        self.server = setup.Setup(LOOP, (LOOP, 0), web=self.web, tls=self.tls, resolve=self.resolve)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)

    def request(self, path, data=None, expected=200, headers=None, method=None):
        headers = dict(headers or {})
        if isinstance(data, dict):
            data = json.dumps(data).encode()
            headers.setdefault("Content-Type", "application/json")
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        with contextlib.closing(conn):
            conn.request(method or ("GET" if data is None else "POST"), path, data, headers)
            res = conn.getresponse()
            body = res.read()
            self.assertEqual(res.status, expected, body)
            self.assertIsNone(res.getheader("Set-Cookie"))
            self.assertIsNone(res.getheader("Access-Control-Allow-Origin"))
            self.assertEqual(res.getheader("Cache-Control"), "no-store")
            if path in setup.ASSETS and expected == 200:
                self.assertEqual(res.getheader("Content-Type"), setup.ASSETS[path][1])
                return body
            self.assertIn("application/json", res.getheader("Content-Type"))
            reply = json.loads(body)
            if expected >= 400:
                self.assertEqual(set(reply), {"error"})
            return reply

    def apply(self, name=HOST, mode="auto", expected=202):
        return self.request("/setup/apply", dict(domain=name, mode=mode), expected)

    def test_static_only(self):
        for path, (file, _) in setup.ASSETS.items():
            self.assertEqual(self.request(path), file.encode())
        self.assertEqual(self.request("/setup/info"), dict(domain="", ip=LOOP, importReady=False))
        for path in ["/login", "/api", "/.env", "/../privkey.pem", "/%2e%2e/privkey.pem",
                     "/setup/apply", "/setup/status?id=bad", "/?url=x", "/setup/info?password=x"]:
            self.request(path, expected=404)
        self.request("/login", {}, 404)
        self.request("/", method="PUT", expected=405)
        self.request("/setup/info", headers={"Host": "attacker.example"}, expected=403)
        self.request("/setup/apply", {"domain": HOST, "mode": "auto"}, 403,
                     {"Origin": "http://other.example"})

    def test_join_assets(self):
        for path, (file, _) in setup.ASSETS.items():
            source = ROOT / "web"
            content = (source / file).read_bytes()
            (self.web / file).write_bytes(content)
            self.assertEqual(self.request(path), content)
        html = (self.web / "https-setup.html").read_text(encoding="utf-8")
        for route in ["/setup/apply", "/setup/info", "/setup/status?id=", "/mountains.webp", "/cogniva.svg"]:
            self.assertIn(route, html)

    def test_strict_input(self):
        for name in ["127.0.0.1", "[::1]", "https://site.example", "x.example:80", "site.example/",
                     "*.example", "bad..example", "站点.example", "a"*64+".example", "a.invalid\n",
                     "-bad.example", "x-.example", "localhost", "x.example..", None, [], 3]:
            self.apply(name, expected=400)
        self.apply(mode="dns", expected=400)
        self.request("/setup/apply", dict(domain=HOST, mode="auto", password="dummy"), 400)
        self.request("/setup/apply", b"{}", 415)
        self.request("/setup/apply", b"{"*1025, 413, {"Content-Type": "application/json"})
        self.request("/setup/apply", b"{", 400, {"Content-Type": "application/json"})
        self.resolve.assert_not_called()

    def test_dns(self):
        for value in [set(), {"192.0.2.8"}, {LOOP, "192.0.2.8"}]:
            self.resolve.return_value = value
            self.apply(expected=400)
        self.resolve.return_value = {LOOP, "::1"}
        self.assertIn("IPv6", self.apply(expected=400)["error"])
        self.resolve.side_effect = socket.gaierror()
        self.apply(expected=400)
        with patch.object(socket, "getaddrinfo", return_value=[(0, 0, 0, "", (LOOP, 443))]) as lookup:
            self.assertEqual(setup.addresses(HOST), {LOOP})
            lookup.assert_called_once_with(HOST+".", 443, 0, socket.SOCK_STREAM)

    def test_pem(self):
        self.apply(mode="import", expected=400)
        self.tls.mkdir()
        self.assertTrue(self.request("/setup/info")["importReady"])
        (self.tls / "fullchain.pem").touch()
        self.apply(mode="import", expected=400)
        (self.tls / "privkey.pem").touch()
        with patch.object(Path, "read_bytes", side_effect=AssertionError("no material reads")):
            self.assertTrue(self.apply(mode="import")["ok"])
            self.request("/privkey.pem", expected=404)

    def test_caddy(self):
        for base in (self.tls, self.tls / "caddy"):
            directory = base / "certificates" / setup.ISSUER / HOST
            directory.mkdir(parents=True)
            for suffix in (".crt", ".key"):
                (directory / (HOST+suffix)).touch()
            self.apply(mode="import", expected=400)
            (directory / (HOST+".json")).touch()
            self.apply("mismatch.example", "import", 400)
            self.assertTrue(self.apply(mode="import")["ok"])
            self.server.decide(False)

    def test_cancel_confirm(self):
        tty = io.StringIO()
        first = self.apply(" Site.Example. ")
        self.assertRegex(first["id"], "^[0-9a-f]{32}$")
        url = "/setup/status?id="+first["id"]
        self.assertEqual(self.request(url), {"state": "waiting"})
        self.apply("second.example", expected=409)
        self.assertEqual(self.server.pending[1], (HOST, "auto"))
        answers = iter([b" \n", b"\n"])
        prompts = []
        def respond(prompt):
            prompts.append(prompt)
            return next(answers)
        done = []
        worker = threading.Thread(target=lambda: done.append(setup.terminal(self.server, tty, respond)), daemon=True)
        worker.start()
        for _ in range(25):
            if self.request(url)["state"] == "rejected":
                break
        self.assertEqual(self.request(url)["state"], "rejected")
        second = self.apply("second.example")
        status = "/setup/status?id="+second["id"]
        for _ in range(25):
            if self.request(status)["state"] == "confirmed":
                break
        self.assertEqual(self.request(status)["state"], "confirmed")
        worker.join(1)
        self.assertEqual(done, [("second.example", "auto")])
        self.assertIn("site.example", prompts[0])
        self.assertIn("second.example", prompts[1])
        self.assertIn("自动申请", prompts[1])
        self.assertIn("http://127.0.0.1/", tty.getvalue())

    def test_terminal_closed(self):
        result = self.apply()
        for raw in [b"", b"no-newline"]:
            with self.assertRaises(EOFError):
                setup.terminal(self.server, io.StringIO(), lambda _:raw)
            self.assertEqual(self.request("/setup/status?id="+result["id"])["state"], "waiting")

    def test_main_stdout(self):
        flush = Mock()
        termios = types.SimpleNamespace(tcflush=flush, TCIFLUSH=0)
        self.tls.mkdir()
        (self.tls / "fullchain.pem").touch()
        (self.tls / "privkey.pem").touch()
        self.apply(mode="import")
        self.server.seen.set()
        with patch.dict(sys.modules, {"termios":termios}), patch.object(sys, "argv", ["setup","--ip","8.8.8.8"]), \
             patch.object(sys.stdin, "isatty", return_value=True), patch.object(setup, "Setup", return_value=self.server), \
             patch("builtins.open", return_value=io.StringIO()), patch.object(setup.os, "read", return_value=b"\n"), \
             patch.object(threading.Thread, "start"), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(setup.main(), 0)
            flush.assert_called_once_with(0, 0)
            self.assertEqual(output.getvalue(), "site.example import\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
