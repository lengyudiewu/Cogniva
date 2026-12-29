"""Public installation, Unix worker and authenticated domain lifecycle, all offline."""
import io
import secrets
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ops"))
import https_setup as worker
import public_site as site
import tls_import
import upgrade
sys.path.insert(0, str(ROOT))
import app


class Install(unittest.TestCase):
    def test_unattended_ip(self):
        script = (ROOT / "install.sh").read_text("utf8")
        # Hashing the mounted worker sources for Compose does not execute them.
        fingerprint="sha256sum Caddyfile ops/https_setup.py ops/tls_import.py"
        self.assertIn(fingerprint,script)
        script=script.replace(fingerprint,"sha256sum",1)
        for token in ("read -r -p", "https_setup.py", "tls_import.py", "/run/cogniva-tls", "setup_https", "import_https"):
            self.assertNotIn(token, script)
        self.assertIn("export SITE_TYPE=ip", script)
        self.assertIn('export SITE_DOMAIN="$domain" COGNIVA_SITE=1', script)
        self.assertIn("up -d --no-deps ingress certificates", script)
        self.assertIn("COGNIVA_ORIGIN=\"https://$domain\"", script)
        self.assertLess(script.index("path=/;"), script.index("mv -T .https-pending"))
        self.assertLess(script.index("mv -T .https-pending"), script.index("login-info >/dev/tty"))
        caddy = (ROOT / "Caddyfile").read_text()
        http = caddy.split("http:// {", 1)[1].split("\n}", 1)[0]
        self.assertIn("auto_https disable_redirects", caddy)
        self.assertIn("reverse_proxy web:8080", http)
        self.assertIn("header_up X-Cogniva-Protocol {http.request.scheme}", http)
        self.assertIn("respond @private 404", http)
        self.assertIn("/mcp/*", http)
        self.assertNotIn("paperclip:", http)
        self.assertIn("profile shortlived", caddy)
        self.assertIn("admin unix//", caddy)

    @unittest.skipUnless(shutil.which("bash") and shutil.which("python3"), "Bash and python3 required")
    def test_rate_limit_and_retry(self):
        script = (ROOT / "install.sh").read_text("utf8")
        functions = script[script.index("public_ip()"):script.index("main() {")]
        fixture = dict(identifier="1.1.1.1", logger="tls.obtain", ts=102,
                       error="HTTP 429 rateLimited retry after 2099-01-01 02:00:00 UTC")
        shell = functions + """
set -eu
python3(){ command python3 -X utf8 "$@"; }
domain=1.1.1.1 issuance_start=100
docker(){ cat; }
public_ip <<<"$domain"
! public_ip <<<"127.0.0.1"
domain_ok "desk.example"
! domain_ok "domain.invalid/path"
certificate_limit
"""
        result = subprocess.run([shutil.which("bash"), "-c", shell], input=json.dumps(fixture)+"\n",
                                capture_output=True, encoding="utf8", check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2099-01-01 02:00:00 UTC", result.stdout)
        self.assertIn("2099-01-01 10:00:00", result.stdout)

    @unittest.skipUnless(shutil.which("bash"), "Bash required")
    def test_runtime_installs_curl_when_docker_and_python_are_present(self):
        script=(ROOT/"install.sh").read_text("utf8")
        fragment=script[script.index("    if ! command -v python3"):script.index("    boot_run docker_probe info")]
        harness="""
set -eu
command(){ [[ "$2" != "$missing" ]]; }
boot_run(){ "$@"; }
docker_probe(){ return 0; }
apt_run(){ printf '%s\\n' "$*"; }
runtime(){
""" + fragment + """
}
missing=curl
runtime
missing=
runtime
"""
        result=subprocess.run([shutil.which("bash"),"-c",harness],capture_output=True,encoding="utf8")
        self.assertEqual(result.returncode,0,result.stderr)
        update,install=result.stdout.splitlines()
        self.assertTrue(update.endswith(" update"))
        self.assertIn("curl",install.split())

    @unittest.skipUnless(shutil.which("bash"), "Bash required")
    def test_resume_when_engine_is_stopped(self):
        # Run the original fragment with in-process shell doubles only.
        script = (ROOT / "install.sh").read_text("utf8")
        fragment = script[script.index("    if [[ -z $prior ]]; then"):script.index("    begin 3 识别访问地址")]
        harness = script[script.index("boot_run() {"):script.index("quiet() {")] + """
set -eu
dir=. work=. prior=existing pending= engine=off
die(){ exit 31; }
begin(){ :; }
checkpoint(){ :; }
done_step(){ :; }
quiet(){ "$@"; }
systemctl(){ [[ "$*" == 'enable --now docker' ]] || exit 32; engine=on; }
docker(){
    case $1 in
        compose|buildx) return 0 ;;
        info) [[ $engine == on ]] ;;
        ps) [[ $engine == on ]] || return 1; printf running ;;
        *) exit 33 ;;
    esac
}
python3(){ :; }
curl(){ :; }
apt-get(){ exit 34; }
"""
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".https-pending").write_text("ip\n")
            result = subprocess.run([shutil.which("bash"), "-c", harness + 'resume(){\n' + fragment + '[[ $engine == on && -z $pending ]]\n}\nresume'],
                                    cwd=tmp, capture_output=True, encoding="utf8")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_upgrade_and_resume(self):
        for version, digest in (
            ("v0.3.0-preview.10", "697c433a3581508df0ba3eca0216ad69b5090f1dfd01960a41b2b5e0e1661357"),
            ("v0.3.0-preview.10-r2", "d9382850509f87143f61a67c5289fb697c6f40124b29b8d23441d3ae50dfe473")
        ):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                source = root / "new"
                (source / "ops").mkdir(parents=True)
                (source / "ops/previous.json").write_text(json.dumps({version:{}}))
                (source / ".release").write_text("next desk.example\n")
                (root / ".https-pending").write_text("ip\n")
                release = root / ".release"
                release.write_text(version + " desk.example\nbad\n")
                with self.assertRaises(SystemExit):
                    upgrade.apply(source, root)
                release.write_text(version + " desk.example\n" + digest + "\n")
                upgrade.apply(source, root)
                self.assertEqual(release.read_text(), "next desk.example\n")
                self.assertEqual((root / ".https-pending").read_text(), "ip\n")


class Worker(unittest.TestCase):
    def test_no_ip_or_inactive_export(self):
        with patch.multiple(site, ENABLED=True, BASE="1.1.1.1"), patch.object(site, "active", return_value="desk.example"):
            for host in ("1.1.1.1", "", "other.example"):
                with self.assertRaisesRegex(site.Problem, "domain_invalid"):
                    site.download(dict(domain=host))
        for action in ("info", "export", "import", "auto"):
            with self.assertRaisesRegex(tls_import.Problem, "domain_invalid"):
                worker.handle(io.BytesIO(json.dumps(dict(domain="1.1.1.1", action=action)).encode()))

    def test_explicit_automatic_domain(self):
        with tempfile.TemporaryDirectory() as folder, patch.multiple(worker,CUSTOM=Path(folder),BASE="1.1.1.1"), \
             patch.object(worker,"reload_caddy"),patch.object(worker,"managed",return_value=(b"chain",b"key",False)), \
             patch.object(worker,"expiry",return_value=123):
            stream=io.BytesIO(b'{"domain":"desk.example","action":"auto"}\n'+b"a"*64+b"\ncommitted\n")
            with patch.object(worker,"send"):
                self.assertFalse(worker.handle(stream)["manual"])
            self.assertIn("https://desk.example",worker.current()[0])
            self.assertIn("import workspace",worker.current()[0])

    def test_migrate_old_automatic_domain_only(self):
        with tempfile.TemporaryDirectory() as folder,patch.multiple(worker,CUSTOM=Path(folder),BASE="1.1.1.1",
                SITE=Path(folder)/"domain"),patch.object(worker,"reload_caddy") as reload:
            for address in ("http://desk.example","https://1.1.1.1","invalid"):
                worker.SITE.write_text(address)
                worker.restore_automatic_domain()
                reload.assert_not_called()
            worker.SITE.write_text("https://desk.example:8443")
            worker.restore_automatic_domain()
            reload.assert_called_once_with(*worker.current())
            self.assertIn("https://desk.example",worker.current()[0])
            worker.persist(*worker.imported("desk.example",Path(folder)/"import"))
            worker.restore_automatic_domain()
            self.assertEqual(reload.call_count,1)
            self.assertIn("private.key",worker.current()[0])

    def test_dns_auto_waits_for_background_issuance(self):
        with tempfile.TemporaryDirectory() as folder,patch.multiple(site,BASE="1.1.1.1",ENABLED=True,ROOT=Path(folder)), \
             patch.object(site,"resolve",return_value={"1.1.1.1"}),patch.object(site,"socket") as transport, \
             patch.object(site.time,"sleep") as sleep,patch.object(site,"verify",side_effect=[site.ssl.SSLError(),"a"*64]):
            stream=transport.socket.return_value.__enter__.return_value.makefile.return_value.__enter__.return_value
            stream.readline.side_effect=[b'{"verify":true}',b'{"publish":true}',b'{"manual":false,"expires":123}']
            response=site.apply("desk.example",{"mode":"auto"})
            self.assertEqual(response["origin"],"https://desk.example")
            sleep.assert_called_once_with(1)

    def test_same_host_rotation_may_commit_before_publish_ack(self):
        for lost,confirmed in [(True,True),(False,True),(True,False)]:
            with self.subTest(lost=lost,confirmed=confirmed),tempfile.TemporaryDirectory() as folder, \
                 patch.multiple(site,BASE="1.1.1.1",ENABLED=True,ROOT=Path(folder)), \
                 patch.object(site,"resolve",return_value={"1.1.1.1"}),patch.object(site,"socket") as transport, \
                 patch.object(site,"verify",side_effect=["a"*64,("a" if confirmed else "b")*64]):
                (Path(folder)/"domain").write_text("desk.example")
                (Path(folder)/"domain.new").mkdir()
                stream=transport.socket.return_value.__enter__.return_value.makefile.return_value.__enter__.return_value
                stream.readline.side_effect=[b'{"verify":true}', b'' if lost else b'{"publish":true}',
                                             b'{"manual":true,"expires":123}']
                result=site.apply("desk.example",{"mode":"import","files":'["dummy"]'})
                self.assertEqual(result["origin"],"https://desk.example")
                self.assertEqual(bool(result.get("verificationPending")),not confirmed)
                if confirmed:self.assertTrue(result["certificate"]["manual"])
                writes=[a.args[0] for a in stream.write.call_args_list]
                self.assertEqual(sum(b'"action": "import"' in data for data in writes),1)

    def test_post_commit_reconciliation(self):
        for changed in (False,True):
            with tempfile.TemporaryDirectory() as folder, patch.multiple(site,BASE="1.1.1.1",ENABLED=True,ROOT=Path(folder)), \
                 patch.object(site,"resolve",return_value={"1.1.1.1"}),patch.object(site,"socket") as transport, \
                 patch.object(site,"verify",side_effect=["a"*64,("b" if changed else "a")*64]):
                stream=transport.socket.return_value.__enter__.return_value.makefile.return_value.__enter__.return_value
                stream.readline.side_effect=[b'{"verify":true}', b'{"publish":true}', b'', b'{"manual":false,"expires":123}']
                response=site.apply("desk.example",{"mode":"auto"})
                self.assertEqual(response["origin"],"https://desk.example")
                self.assertEqual(bool(response.get("verificationPending")),changed)
                if not changed:self.assertEqual(response["certificate"]["expires"],123)

    def test_disconnected_peer(self):
        # The write and the file wrapper's final flush may both raise BrokenPipeError.
        client, server = socket.socketpair()
        client.close()
        worker.serve_client(server)
        client, server = socket.socketpair()
        with client:
            client.sendall(b'{"domain":"127.0.0.1","action":"info"}\n')
            worker.serve_client(server)
            self.assertEqual(json.loads(client.recv(1024))["error"], "api.domain_invalid")

    def test_site_write_denied_restores_previous_import(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "domain").write_text("desk.example")
        (folder / "domain.new").mkdir()  # Fail the actual staging write.
        old = worker.imported("desk.example", folder / "old")
        client, server = socket.socketpair()
        with patch.multiple(site, BASE="1.1.1.1", ENABLED=True, ROOT=folder), \
             patch.multiple(worker, CUSTOM=folder, SITE=folder/"domain"), \
             patch.object(site, "resolve", return_value={"1.1.1.1"}), \
             patch.object(site, "verify", return_value="a"*64), \
             patch.object(site, "socket") as transport, \
             patch.object(worker, "managed", return_value=(b"chain", b"key", False)), \
             patch.object(worker, "reload_caddy") as reload, patch.object(worker, "expiry", return_value=123):
            worker.persist(*old)
            thread = threading.Thread(target=worker.serve_client, args=(server,))
            thread.start()
            with client:
                transport.socket.return_value.__enter__.return_value.makefile = client.makefile
                with self.assertRaisesRegex(site.Problem, "domain_tls"):
                    site.apply("next.example", dict(mode="auto"))
            thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertEqual(site.active(), "desk.example")
            self.assertEqual(worker.current(), old)
            reload.assert_called_with(*old)

    @unittest.skipUnless(os.name == "posix", "Linux Unix socket")
    def test_socket_exchange_and_trusted_digest(self):
        with tempfile.TemporaryDirectory() as folder, socket.socket(socket.AF_UNIX) as listener:
            path = Path(folder) / "domain.sock"
            listener.bind(str(path))
            listener.listen()
            listener.settimeout(4)
            def accept():
                conn, _ = listener.accept()
                worker.serve_client(conn)
            with patch.multiple(site, API=path, BASE="1.1.1.1", ENABLED=True, ROOT=Path(folder)), \
                 patch.object(site, "resolve", return_value={"1.1.1.1"}), \
                 patch.object(site, "verify", return_value="a"*64), \
                 patch.object(worker, "reload_caddy"),patch.object(worker, "CUSTOM", Path(folder)), \
                 patch.object(worker, "managed", return_value=(b"chain", b"key", False)) as managed, \
                 patch.object(worker, "expiry", return_value=123):
                thread = threading.Thread(target=accept)
                thread.start()
                res = site.apply("desk.example", dict(mode="auto"))
                thread.join(5)
                managed.assert_called_once_with("desk.example", "a"*64)
                self.assertEqual(res["certificate"], {"manual":False, "expires":123})
                self.assertEqual(site.active(), "desk.example")

class Web(unittest.TestCase):
    def test_login_password_site_and_zone_resume(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(app, STATE=root, ORIGIN="https://1.1.1.1"))
        self.enterContext(patch.multiple(site, ROOT=root, BASE="1.1.1.1", ENABLED=True, API=root/"api.sock"))
        self.enterContext(patch.object(site, "resolve", return_value={"1.1.1.1"}))
        def exchange(name, action, **kwargs):
            if action == "auto":site.publish(name)
            return {"manual":False,"expires":123}
        self.enterContext(patch.object(site, "exchange", side_effect=exchange))
        if not app.ZONES:
            self.enterContext(patch.multiple(app, ZONES=["UTC"], ZoneInfo=lambda name: name))
        initial, new = secrets.token_urlsafe(), secrets.token_urlsafe()
        app.initialize(initial)
        cookie = ""
        def request(path, expected=200, **form):
            nonlocal cookie
            data = json.dumps(form).encode()
            env = dict(REQUEST_METHOD="POST", PATH_INFO="/api/"+path, HTTP_COOKIE=cookie,
                       CONTENT_TYPE="application/json", HTTP_HOST="1.1.1.1", HTTP_ORIGIN=app.ORIGIN,
                       CONTENT_LENGTH=str(len(data)), HTTP_X_COGNIVA="1")
            env["wsgi.input"] = io.BytesIO(data)
            def start(status, headers):
                nonlocal cookie
                self.assertEqual(int(status.split()[0]), expected)
                self.assertEqual(dict(headers)["Cache-Control"], "no-store")
                if "Set-Cookie" in dict(headers):
                    value = dict(headers)["Set-Cookie"]
                    self.assertIn("Secure", value)
                    cookie = value.split(";")[0]
            return json.loads(b"".join(app.app(env, start)))
        request("site/export", 401)
        request("login", username="admin", password=initial)
        request("site", 403, domain="desk.example")
        request("site/export", 403)
        request("password", new=new, confirm=new)
        self.assertEqual(request("site", domain="desk.example", mode="auto")["domain"], "desk.example")
        request("site/export", 401, domain="1.1.1.1")
        request("login", username="admin", password=new)
        request("site/export", 400, domain="1.1.1.1")
        request("zone", zone="UTC")
        request("logout")
        request("login", username="admin", password=new)
        with app.connect() as db:
            row = db.execute("SELECT zone,step FROM owner").fetchone()
            self.assertEqual(tuple(row), ("UTC", "choose"))
        self.assertEqual(site.active(), "desk.example")
