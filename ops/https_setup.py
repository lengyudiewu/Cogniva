"""Temporary HTTP domain selector. Only the local terminal can authorize a choice."""
import argparse
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sys
import threading

WEB = Path(__file__).resolve().parents[1] / "web"
TLS = Path("/run/cogniva-tls")
ISSUER = "acme-v02.api.letsencrypt.org-directory"
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def addresses(domain):
    # Absolute DNS name, without local search suffixes. Reject other A or AAAA answers.
    return {a[4][0] for a in socket.getaddrinfo(domain + ".", 443, 0, socket.SOCK_STREAM)}


def materials(root, domain):
    def regular(p):
        return p.is_file() and p.resolve() == p

    base = root / "caddy" if (root / "caddy").is_dir() else root
    folder = base / "certificates" / ISSUER / domain
    if folder.is_dir():
        return all(regular(folder / (domain + ext)) for ext in (".crt", ".key", ".json"))
    return regular(root / "fullchain.pem") and regular(root / "privkey.pem")


def choice(data, server):
    if not isinstance(data, dict) or set(data) != {"domain", "mode"} or data["mode"] not in ("auto", "import"):
        raise ValueError("请填写域名并选择证书方式。")
    name = data["domain"]
    if not isinstance(name, str) or not name.isascii():
        raise ValueError("请填写完整的 ASCII 域名。")
    name = name.strip(" ").lower().removesuffix(".")
    if len(name) > 253 or not DOMAIN.fullmatch(name):
        raise ValueError("请填写完整域名，不含协议、端口、路径或 IP。")
    try:
        answers = server.resolve(name)
        if any(":" in addr for addr in answers):
            raise ValueError(f"域名含 IPv6 地址，请移除 AAAA 记录，仅保留指向 {server.ip} 的 A 记录。")
        valid = answers == {server.ip}
    except OSError:
        valid = False
    if not valid:
        raise ValueError(f"请将域名的 A 记录指向 {server.ip}，移除其他地址，等待解析生效后重试。")
    if data["mode"] == "import" and not materials(server.tls, name):
        raise ValueError("请在服务器 /run/cogniva-tls 中放入该域名的 Caddy 备份（.crt、.key、.json）"
                         "或 fullchain.pem 和 privkey.pem。请勿通过网页上传私钥。")
    return name, data["mode"]


class Setup(ThreadingHTTPServer):
    def __init__(self, ip, bind=("0.0.0.0", 80), *, web=WEB, tls=TLS, resolve=addresses):
        self.ip, self.web, self.tls, self.resolve = ip, web, tls, resolve
        self.slots = threading.BoundedSemaphore(24)
        self.lock = threading.Lock()
        self.ready = threading.Event()
        self.seen = threading.Event()
        self.states = OrderedDict()
        self.pending = None
        super().__init__(bind, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def submit(self, selected):
        with self.lock:
            if self.pending:
                return None
            token = secrets.token_hex(16)
            self.pending = token, selected
            self.states[token] = "waiting"
            if len(self.states) > 64:
                self.states.popitem(last=False)
            self.ready.set()
            return token

    def decide(self, accepted):
        with self.lock:
            token, selected = self.pending
            self.states[token] = "confirmed" if accepted else "rejected"
            self.ready.clear()
            if not accepted:
                self.pending = None
            return selected


ASSETS = {"/": ("https-setup.html", "text/html; charset=utf-8"),
          "/cogniva.svg": ("cogniva.svg", "image/svg+xml"),
          "/mountains.webp": ("mountains.webp", "image/webp")}


class Handler(BaseHTTPRequestHandler):
    timeout = 6
    server_version = "Cogniva"
    sys_version = ""

    def log_message(self, *args):
        pass

    def reply(self, code, data, mime="application/json; charset=utf-8"):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def error(self, message, code=400):
        self.reply(code, {"error": message})

    def send_error(self, code, *args):
        self.error("请求格式或方法不支持。", 405 if code == 501 else code)

    def allowed(self):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        expected = self.server.ip + (f":{port}" if port != 80 else "")
        if (host not in (expected, f"{self.server.ip}:{port}") or
                self.headers.get("Origin", "http://" + expected) != "http://" + expected):
            self.error("请从终端显示的地址访问。", 403)
            return False
        return True

    def do_GET(self):
        if not self.allowed():
            return
        s = self.server
        if self.path in ASSETS:
            file, mime = ASSETS[self.path]
            try:
                path = s.web / file
                if path.resolve() != path:
                    raise OSError()
                content = path.read_bytes()
            except OSError:
                return self.error("初始化页面文件缺失。", 404)
            return self.reply(200, content, mime)
        if self.path == "/setup/info":
            return self.reply(200, dict(ip=s.ip, domain="", importReady=s.tls.is_dir()))
        match = re.fullmatch(r"/setup/status\?id=([0-9a-f]{32})", self.path)
        if match:
            with s.lock:
                state = s.states.get(match[1])
            if state:
                self.reply(200, {"state": state})
                if state == "confirmed":
                    s.seen.set()
                return
        self.error("找不到该请求。", 404)

    def do_POST(self):
        if not self.allowed():
            return
        if self.path != "/setup/apply":
            return self.error("找不到该请求。", 404)
        if self.headers.get_content_type() != "application/json":
            return self.error("请提交 JSON 格式的域名和证书方式。", 415)
        size = self.headers.get("Content-Length", "")
        if (self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1
                or not re.fullmatch("[0-9]{1,4}", size) or not 0 < int(size) <= 1024):
            return self.error("请求长度不正确。", 413)
        try:
            raw = self.rfile.read(int(size))
            if len(raw) != int(size):
                raise ValueError()
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            return self.error("请求格式不正确。")
        if self.server.pending:
            return self.error("已有申请等待终端确认，请稍后再试。", 409)
        try:
            selected = choice(data, self.server)
        except ValueError as exc:
            return self.error(str(exc))
        token = self.server.submit(selected)
        if not token:
            return self.error("已有申请等待终端确认，请稍后再试。", 409)
        self.reply(202, dict(ok=True, id=token))


def terminal(server, tty, read):
    print(f"\n请在浏览器打开 http://{server.ip}/ 选择域名和证书方式。"
          "\n此页面仅用于初始化，请勿输入密码或私钥。", file=tty, flush=True)
    while True:
        server.ready.wait()
        name, mode = server.pending[1]
        label = "自动申请" if mode == "auto" else "导入服务器已有证书"
        line = read(f"\n域名  {name}\n方式  {label}\n仅确认本人刚提交的域名。按回车同意，输入任意字符后回车取消。 ")
        if not line or not line.endswith(b"\n"):
            raise EOFError()
        if line == b"\n":
            selected = server.decide(True)
            server.seen.wait(3)
            return selected
        server.decide(False)
        print("已取消，等待网页重新提交。", file=tty, flush=True)


def main():
    import termios
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", required=True, type=ipaddress.IPv4Address)
    ip = parser.parse_args().ip
    if not ip.is_global or ip.is_multicast or not sys.stdin.isatty():
        parser.error("需要公网 IPv4 和原安装终端。")
    with open("/dev/tty", "w", encoding="utf-8") as tty:
        def read(prompt):
            # Discard buffered Enter presses from earlier installer steps.
            termios.tcflush(0, termios.TCIFLUSH)
            print(prompt, file=tty, flush=True)
            return os.read(0, 4096)

        try:
            with Setup(str(ip)) as server:
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    selected = terminal(server, tty, read)
                finally:
                    server.shutdown()
        except (EOFError, KeyboardInterrupt, OSError):
            print("初始化未确认。请检查原终端和 80 端口，重新运行安装程序。", file=tty)
            return 1
        print(*selected)
        return 0


if __name__ == "__main__":
    sys.exit(main())
