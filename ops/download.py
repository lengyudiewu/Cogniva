"""Download a pinned file using independently verifiable HTTP ranges."""
import concurrent.futures
import hashlib
import http.client
import shutil
import threading
import time
import urllib.error
import urllib.request

BLOCK = 256 * 1024

def digest(path, verify=None):
    with path.open("rb") as f:
        h = hashlib.sha256()
        if verify:
            total = path.stat().st_size
            verify(0, total)
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
            if verify:
                verify(f.tell(), total)
        return h.hexdigest()

def manifest(path, chunk_size):
    with path.open("rb") as stream:
        parts = [hashlib.sha256(b).hexdigest() for b in iter(lambda: stream.read(chunk_size), b"")]
    return dict(size=path.stat().st_size, sha256=digest(path), chunk=chunk_size, parts=parts)

class NoRange(Exception):
    pass

def fetch(url, target, meta, workers, update, notify=print, verify=None):
    """Store verified chunks on disk until the entire file has passed SHA-256."""
    total, size, hashes = meta["size"], meta["chunk"], meta["parts"]
    if not url.startswith("https://") or size <= 0 or total <= 0 or len(hashes) != (total + size - 1) // size:
        raise ValueError("下载清单无效")
    cache = target.parent / (target.name + ".pieces")
    if cache.is_symlink() or target.is_symlink():
        raise ValueError("下载目录异常")
    cache.mkdir(mode=0o700, exist_ok=True)
    chunks = [cache / str(n) for n in range(len(hashes))]
    partial = target.with_suffix(".part")
    if any(p.is_symlink() for p in chunks + [partial]):
        raise ValueError("下载路径异常")
    counts = [0] * len(chunks)
    start = time.monotonic()
    received = 0
    lock = threading.Lock()
    stop = threading.Event()

    def report(n, pos, inc=0):
        nonlocal received
        with lock:
            received += inc
            counts[n] = pos
            update(sum(counts), total, received / max(.1, time.monotonic() - start))

    def transfer(n, retries=2):

        path = chunks[n]
        offset = size * n
        length = min(size, total - offset)
        for attempt in range(retries):
            if stop.is_set():
                return
            done = path.stat().st_size if path.exists() else 0
            if done >= length:
                if done == length and digest(path) == hashes[n]:
                    report(n, done)
                    return
                path.unlink()
                done = 0
            report(n, done)
            end = offset + length - 1
            request = urllib.request.Request(url, headers={"Range": f"bytes={offset+done}-{end}",
                                                           "Accept-Encoding": "identity"})
            try:
                with urllib.request.urlopen(request, timeout=25) as response:
                    if response.status == 200:
                        raise NoRange()
                    if (response.status != 206 or
                            response.headers.get("Content-Range") != f"bytes {offset+done}-{end}/{total}"):
                        raise NoRange()
                    with path.open("ab") as out:
                        while done < length and not stop.is_set():
                            data = response.read(min(BLOCK, length - done))
                            if not data:
                                raise EOFError()
                            out.write(data)
                            done += len(data)
                            report(n, done, len(data))
                if stop.is_set():
                    return
                if digest(path) == hashes[n]:
                    return
                path.unlink()
                raise ValueError("分段校验失败")
            except (OSError, http.client.HTTPException, EOFError, ValueError) as exc:
                if isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 405, 416):
                    raise NoRange() from None
                reason = getattr(exc, "code", None) or type(exc).__name__
                notify(f"分段 {n+1} 传输中断 ({reason})，将自动重试")
                if attempt + 1 == retries:
                    return False
                stop.wait(1 + attempt)

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            work = [pool.submit(transfer, n) for n in range(len(chunks))]
            try:
                ids = {task:n for n, task in enumerate(work)}
                retry = [ids[t] for t in concurrent.futures.as_completed(work) if t.result() is False]
            finally:
                stop.set()
        # A congested source may reject simultaneous requests. Retry only
        # incomplete pieces serially, then fall back to the normal URL.
        stop.clear()
        for n in retry:
            if transfer(n, 1) is False:
                raise NoRange()
    except NoRange:
        notify("切换到单连接下载")
        # Some mirrors ignore Range or cache an unrelated interval.
        counts[:] = [0] * len(chunks)
        with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as out:
            if response.status != 200:
                raise RuntimeError("下载源未返回完整文件")
            while data := response.read(BLOCK):
                if out.tell() + len(data) > total:
                    raise RuntimeError("下载大小异常")
                out.write(data)
                report(0, out.tell(), len(data))
    else:
        with partial.open("wb") as out:
            for path in chunks:
                with path.open("rb") as input_stream:
                    shutil.copyfileobj(input_stream, out, BLOCK)
    if partial.stat().st_size != total or digest(partial, verify) != meta["sha256"]:
        raise RuntimeError("下载校验失败，未启用")
    partial.replace(target)
    for path in chunks:
        path.unlink(missing_ok=True)
    try:
        cache.rmdir()
    except OSError:
        pass
