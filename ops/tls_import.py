"""Offline, resumable TLS import for a stopped Cogniva ingress data volume."""
import argparse
import ctypes
import getpass
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import warnings


# Issuer key of the ACME policies in Caddyfile. Only import their managed assets.
ISSUER = "acme-v02.api.letsencrypt.org-directory"
DEFAULT = Path("/run/cogniva-tls")
OPENSSL = "/usr/bin/openssl"
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
CERT = re.compile(rb"-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----")
LIMIT = 262144


class Problem(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Problem(message)


def is_ip(host):
    try:
        ipaddress.IPv4Address(host)
        return True
    except ValueError:
        return False


def domain(name):
    require(len(name) <= 253 and DOMAIN.fullmatch(name), "域名格式不正确，请只填完整域名。")
    return name


def plain(path):
    require(path.is_absolute() and path.resolve(strict=True) == path,
            "请使用绝对路径，不能包含符号链接。")
    return path


def read(path):
    plain(path)
    flags = os.O_BINARY if os.name == "nt" else os.O_NOFOLLOW | os.O_NONBLOCK
    flags |= os.O_RDONLY
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= LIMIT,
                "需要独立的普通文件，大小不超过 256 KiB。")
        data = stream.read(LIMIT + 1)
        require(len(data) == info.st_size, "读取时文件发生变化，请重试。")
        return data


def write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def openssl(data, message, *args):
    result = subprocess.run([OPENSSL, *args], input=data, capture_output=True, timeout=15,
                            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    require(result.returncode == 0, message)
    return result.stdout


def private_key(data):
    password = b""
    if b"ENCRYPTED" in data:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("私钥解密密码（不回显） ").encode()
    # OpenSSL consumes the password line first, then the PEM on the same pipe.
    return openssl(password + b"\n" + data, "无法读取 PEM 私钥，请检查文件和密码。",
                   "pkey", "-passin", "stdin", "-outform", "PEM")


def verify(host, chain, key, path):
    blocks = CERT.findall(chain)
    require(len(blocks) >= 2 and not CERT.sub(b"", chain).strip(),
            "需要 PEM 全链文件，首张为站点证书，后接中间证书。")
    leaf = blocks[0] + b"\n"
    public = openssl(leaf, "站点证书格式错误。", "x509", "-pubkey", "-noout")
    require(public == openssl(key, "私钥格式错误。", "pkey", "-pubout", "-passin", "pass:"),
            "证书与私钥不匹配。")
    names = openssl(leaf, "无法读取证书使用范围。", "x509", "-noout", "-ext", "subjectAltName")
    option, marker = ("-verify_ip", b"IP Address:") if is_ip(host) else ("-verify_hostname", b"DNS:")
    require(marker in names, "证书缺少主机名或 IP 使用范围。")
    openssl(leaf, "证书链校验失败，请检查有效期、主机名、签发机构和中间证书。",
            "verify", "-purpose", "sslserver", option, host, "-untrusted", str(path))


def registration(source, stage, accounts):
    users = Path("acme") / ISSUER / "users"
    folder = source / users
    if not accounts or not folder.is_dir():
        return
    for entry in plain(folder).iterdir():
        name = entry.name
        if not re.fullmatch(r"[a-zA-Z0-9_@.+-]{1,180}", name) or not entry.is_dir():
            continue
        meta = entry / (name + ".json")
        if not meta.is_file():
            continue
        data = read(meta)
        obj = json.loads(data)
        uri = obj.get("location") or obj.get("uri")
        if uri in accounts and obj.get("status") == "valid":
            dest = stage / users / name / meta.name
            write(dest, data)
            write(dest.with_suffix(".key"), private_key(read(meta.with_suffix(".key"))))


def publish(source, dest):
    # Linux renameat2 publishes the whole tree without replacing even an empty directory.
    if os.name == "nt":
        source.rename(dest)
    else:
        libc = ctypes.CDLL(None, use_errno=True)
        require(libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(dest), 1) == 0,
                "证书目录已存在或无法安全写入，未覆盖。")


def identical(stage, dest):
    info = dest.lstat()
    if os.name == "posix" and (info.st_uid != os.geteuid() or info.st_mode & 0o077):
        return False
    if stage.is_file():
        return stat.S_ISREG(info.st_mode) and read(stage) == read(dest)
    if not stat.S_ISDIR(info.st_mode):
        return False
    expected = {p.name for p in stage.iterdir()}
    return expected == {p.name for p in dest.iterdir()} and all(
        identical(stage / name, dest / name) for name in expected)


def caddy_folder(folder):
    plain(folder)
    return plain(folder / "caddy") if (folder / "caddy").is_dir() else folder


def inputs(host, ask, directory=None):
    if directory is not None:
        # The web setup selects a DNS name only. Paths and key material stay local.
        domain(host)
        source = caddy_folder(directory)
        if (source / "certificates" / ISSUER / host).is_dir():
            return source, [host]
        require((directory / "fullchain.pem").is_file() and (directory / "privkey.pem").is_file(),
                "未找到该域名的 Caddy 备份或 fullchain.pem 和 privkey.pem。")
        return None, [host]

    # Compatibility with the interactive .10 installer.
    if not is_ip(host):
        domain(host)
    mode = ask("证书来源  1. Caddy /data 备份目录（推荐）  2. PEM 全链和私钥  [1] ") or "1"
    require(mode in ("1", "2"), "请选择 1 或 2。")
    source = None
    default = ""
    if mode == "1":
        hint = f" [{DEFAULT}]" if DEFAULT.is_dir() else ""
        value = ask(f"备份绝对路径（/data 或其中的 caddy 目录）{hint} ")
        require(value or hint, "请填写 Caddy 备份目录。")
        source = caddy_folder(Path(value) if value else DEFAULT)
        certs = source / "certificates" / ISSUER
        require(certs.is_dir(), "未找到匹配的 Caddy 证书目录。")
        if is_ip(host):
            names = [p.name for p in plain(certs).iterdir() if DOMAIN.fullmatch(p.name)
                     and not p.is_symlink() and all((p / (p.name + ext)).is_file()
                                                    for ext in (".crt", ".key", ".json"))]
            if len(names) == 1:
                default = names[0]
    hosts = [host]
    if is_ip(host):
        hint = f"回车采用 {default}，输入 - 跳过" if default else "可留空"
        extra = ask(f"同时导入的域名（{hint}，仍需在初始化中绑定） ").lower() or default
        if extra and extra != "-":
            hosts.append(domain(extra))
    return source, hosts


def material(source, name, ask, temp, optional, directory=None):
    uri = None
    if source:
        base = source / "certificates" / ISSUER / name
        chain = read(base / (name + ".crt"))
        key = read(base / (name + ".key"))
        metadata = read(base / (name + ".json"))
        obj = json.loads(metadata)
        require(obj.get("sans") == [name], "Caddy 证书元数据与主机不匹配。")
        uri = (obj.get("issuer_data") or {}).get("account")
    else:
        if directory is not None:
            chain = read(directory / "fullchain.pem")
            key = read(directory / "privkey.pem")
        else:
            hint = "（无 IP 证书可留空）" if optional else ""
            value = ask(f"{name} 的 PEM 全链文件绝对路径{hint} ")
            require(value, "未提供证书文件。")
            chain = read(Path(value))
            key = read(Path(ask(name + " 的 PEM 私钥文件绝对路径 ")))
        metadata = json.dumps({"sans": [name], "issuer_data": {}}).encode()
    key = private_key(key)
    crt = temp / (name + ".crt")
    write(crt, chain)
    verify(name, chain, key, crt)
    return chain, key, metadata, uri


def restore(root, host, ask=None, *, directory=None):
    existing = set(plain(root).iterdir())
    require(not existing or existing == {root / "caddy"}, "TLS 数据卷有其他内容，未覆盖。")
    source, hosts = inputs(host, ask, directory)
    with tempfile.TemporaryDirectory(prefix=".tls-", dir=root) as temp:
        stage = Path(temp) / "caddy"
        accounts = set()
        ip_error = ""
        for name in hosts:
            optional = name == host and len(hosts) == 2
            try:
                chain, key, metadata, uri = material(source, name, ask, Path(temp), optional, directory)
            except (Problem, FileNotFoundError, ValueError, AttributeError) as exc:
                if not optional:
                    raise
                ip_error = str(exc) if isinstance(exc, Problem) else "缺少 IP 证书文件或格式有误。"
                continue
            if isinstance(uri, str) and re.fullmatch(r"https://acme-v02\.api\.letsencrypt\.org/acme/acct/\d+", uri):
                accounts.add(uri)
            dest = stage / "certificates" / ISSUER / name
            write(dest / (name + ".crt"), chain)
            write(dest / (name + ".key"), key)
            write(dest / (name + ".json"), metadata)
        if ip_error:
            choice = ask(f"IP 证书无法导入。{ip_error}\n仅导入域名并允许启动后重新申请 IP 证书，请输入 APPLY-IP，其他输入取消 ")
            require(choice == "APPLY-IP", "未确认重新申请 IP 证书，已取消。")
        if source:
            registration(source, stage, accounts)
        require(set(root.iterdir()) == existing | {Path(temp)}, "TLS 数据卷已发生变化，已取消。")
        if existing:
            require(identical(stage, root / "caddy"), "已有证书目录与本次导入不完全一致，未覆盖。")
        else:
            publish(stage, root / "caddy")
    return len(hosts) - bool(ip_error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--host", required=True)
    parser.add_argument("--directory", type=Path, help="Local Caddy backup or PEM directory for one DNS name")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.directory is not None:
            restore(args.root, args.host.lower(), directory=args.directory)
            return 0
        with open("/dev/tty", encoding="utf8") as reader, open("/dev/tty", "w", encoding="utf8") as writer:
            def ask(prompt):
                print(prompt, end="", flush=True, file=writer)
                line = reader.readline()
                require(line, "未收到输入，已取消。")
                return line.strip()
            count = restore(args.root, args.host.lower(), ask)
            print(f"已校验并导入 {count} 个站点的证书，续签由 Caddy 管理。", file=writer)
        return 0
    except Problem as error:
        message = str(error)
    except getpass.GetPassWarning:
        message = "检测到加密私钥，请在可安全输入口令的终端重试。"
    except (KeyboardInterrupt, EOFError):
        message = "输入已取消。"
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError, TypeError, RecursionError):
        message = "请检查终端、文件路径、权限、备份格式及 OpenSSL 是否可用。"
    print("HTTPS 导入失败。" + message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
