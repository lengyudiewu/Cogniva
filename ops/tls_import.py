"""Normalize IP and domain certificate files in the private certificate service."""
import base64
import hashlib
import ipaddress
import re
import ssl
import subprocess
import tempfile
from pathlib import Path

OPENSSL = "/usr/bin/openssl"
LIMIT = 262144
BLOCK = re.compile(rb"-----BEGIN (CERTIFICATE|(?:RSA |EC |ENCRYPTED |DSA )?PRIVATE KEY)-----.*?-----END \1-----", re.S)
PKCS7 = re.compile(rb"-----BEGIN PKCS7-----.*?-----END PKCS7-----", re.S)
PKCS7_SIGNED = b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x02"
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


class Problem(Exception):
    pass


def require(ok, code="api.cert_format"):
    if not ok:
        raise Problem(code)


def run(data, *args, code="api.cert_format"):
    result = subprocess.run([OPENSSL, *args], input=data, capture_output=True, timeout=12)
    if result.returncode:
        if code == "api.cert_container":
            detail = result.stderr.lower()
            if any(token in detail for token in (b"mac verify", b"bad decrypt", b"password", b"cipherfinal")):
                raise Problem("api.cert_password")
            raise Problem("api.cert_format")
        raise Problem(code)
    return result.stdout


def password_line(password):
    raw = password.encode()
    require(len(raw) <= 512 and not any(c in raw for c in (b"\n", b"\r", b"\0")), "api.cert_password")
    return raw + b"\n"


def unpack(data, password, folder):
    # Binary DER and PFX can contain arbitrary bytes. Never derive paths from file names.
    require(0 < len(data) <= LIMIT)
    binary = data.startswith(b"\x30")
    offset = 2 + ((data[1] & 127) if len(data)>1 and data[1]>=128 else 0)
    if binary and data.startswith(PKCS7_SIGNED, offset):
        data = run(data, "pkcs7", "-inform", "DER", "-print_certs")
    elif binary:
        path = folder / "binary"
        path.write_bytes(data)
        # OpenSSL's x509/pkey decoders can silently extract just one item from
        # a PKCS#12 file. Identify its version + PKCS#7 ContentInfo first.
        if not (data[offset:offset+3] == b"\x02\x01\x03" and
                b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07" in data[offset:offset+32]):
            try:
                yield run(data, "x509", "-inform", "DER")
            except Problem:
                encrypted = b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x05" in data[:64]
                yield run(password_line(password), "pkey", "-inform", "DER", "-in", str(path), "-passin", "stdin",
                          code="api.cert_password" if encrypted else "api.cert_format")
            return
        args = ("pkcs12", "-in", str(path), "-nodes", "-passin", "stdin")
        try:
            data = run(password_line(password), *args, code="api.cert_container")
        except Problem as exc:
            if str(exc) != "api.cert_format":
                raise
            data = run(password_line(password), *args, "-legacy", code="api.cert_container")
    else:
        data = PKCS7.sub(lambda block: run(block[0], "pkcs7", "-print_certs"), data)
    blocks = list(BLOCK.finditer(data))
    require(0 < len(blocks) <= 16)
    for block in blocks:
        pem = block[0] + b"\n"
        if block[1] == b"CERTIFICATE":
            yield run(pem, "x509")
        else:
            key = folder / "key"
            key.write_bytes(pem)
            yield run(password_line(password), "pkey", "-in", str(key), "-passin", "stdin",
                      code="api.cert_password" if b"ENCRYPTED" in pem else "api.cert_format")


def fingerprint(chain):
    der = run(chain, "x509", "-outform", "DER")
    return hashlib.sha256(der).hexdigest()


def expiry(chain):
    date = run(chain, "x509", "-noout", "-enddate").decode().strip().split("=", 1)[1]
    return int(ssl.cert_time_to_seconds(date))


def is_ip(host):
    try:
        return str(ipaddress.IPv4Address(host)) == host
    except ValueError:
        return False


def normalize(host, files, password):
    ip = is_ip(host)
    require(ip or (len(host) <= 253 and DOMAIN.fullmatch(host)), "api.domain_invalid")
    require(0 < len(files) <= 12 and sum(map(len, files)) <= LIMIT * 4)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        items = dict.fromkeys(part for data in files for part in unpack(data, password, folder))
        keys = [p for p in items if b"BEGIN PRIVATE KEY" in p]
        certs = [p for p in items if b"BEGIN CERTIFICATE" in p]
        require(certs and len(certs) <= 12)
        require(keys, "api.cert_missing")
        require(len(keys) == 1, "api.cert_pair")
        public = run(keys[0], "pkey", "-pubout", "-passin", "pass:")
        matches = [p for p in certs if run(p, "x509", "-pubkey", "-noout") == public]
        require(len(matches) == 1, "api.cert_pair")
        leaf = matches[0]
        names = run(leaf, "x509", "-noout", "-ext", "subjectAltName")
        # A mixed SAN would also load this key for the other independent Caddy slot.
        require((b"IP Address:" in names) == ip and (b"DNS:" in names) != ip, "api.cert_verify")
        # Reorder intermediates, excluding a supplied self-signed root. Trust only the system store.
        def dn(cert, field):
            return run(cert, "x509", "-noout", "-nameopt", "RFC2253", "-" + field).split(b"=", 1)[1]
        ordered = [leaf]
        certs.remove(leaf)
        while certs:
            issuer = dn(ordered[-1], "issuer")
            parents = [p for p in certs if dn(p, "subject") == issuer]
            require(len(parents) == 1, "api.cert_verify")
            parent = parents[0]
            certs.remove(parent)
            if dn(parent, "issuer") == issuer:
                require(not certs, "api.cert_verify")
                break
            ordered.append(parent)
        args = ["verify", "-purpose", "sslserver", "-verify_ip" if ip else "-verify_hostname", host]
        if len(ordered) > 1:
            path = folder / "intermediates"
            path.write_bytes(b"".join(ordered[1:]))
            args.extend(["-untrusted", str(path)])
        run(leaf, *args, code="api.cert_verify")
        return b"".join(ordered), keys[0]


def export(chain, key, fmt, password):
    if fmt == "pem":
        parts = {"pem": chain + key}
    elif fmt == "pair":
        parts = {"crt": chain, "key": key}
    elif fmt in ("crt", "cer"):
        parts = {fmt: chain if fmt == "crt" else run(chain, "x509", "-outform", "DER")}
    elif fmt in ("pfx", "p12"):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "identity"
            path.write_bytes(chain + key)
            parts = {fmt: run(password_line(password), "pkcs12", "-export", "-in", str(path), "-passout", "stdin")}
    else:
        raise Problem("api.cert_format")
    return {ext: base64.b64encode(data).decode("ascii") for ext, data in parts.items()}
