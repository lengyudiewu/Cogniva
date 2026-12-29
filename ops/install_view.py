"""Shared plain-text installer view and incremental terminal display (Python 3.10+)."""
import datetime as dt
import json
import math
import os
from pathlib import Path
import shutil
import signal
import sys
import time
import unicodedata


STEPS = (
    ("检查系统环境", "Check system"),
    ("准备运行环境", "Prepare runtime"),
    ("识别访问地址", "Identify access address"),
    ("下载知衍", "Download Cogniva"),
    ("下载组件", "Download components"),
    ("部署组件", "Deploy components"),
    ("初始化工作空间", "Initialize workspace"),
    ("检查服务", "Check services"),
    ("配置访问地址", "Configure access address"),
)
STATES = {
    "waiting": ("等待", "Waiting"),
    "awaiting_init": ("待初始化", "Awaiting setup"),
    "downloading": ("下载中", "Downloading"),
    "extracting": ("解压中", "Extracting"),
    "assembling": ("整理中", "Assembling"),
    "building": ("构建中", "Building"),
    "verifying": ("校验中", "Verifying"),
    "cached": ("已缓存", "Cached"),
    "done": ("已完成", "Done"),
    "starting": ("启动中", "Starting"),
    "ready": ("已就绪", "Ready"),
    "running": ("运行中", "Running"),
    "retrying": ("重试中", "Retrying"),
    "failed": ("失败", "Failed"),
}
COMPLETE = {"done", "ready", "cached"}


def language():
    explicit = os.getenv("COGNIVA_LANG")
    if explicit in ("zh", "en"):
        return explicit
    locale = os.getenv("LC_ALL") or os.getenv("LANG", "")
    return "en" if locale.lower().startswith("en_") else "zh"


def _number(value):
    return type(value) in (int, float) and 0 <= value < math.inf


def _clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes:02}:{seconds:02}"


def _clean(value):
    # Progress comes from multiple tools. Only the terminal writer may emit controls.
    if value is None:
        return ""
    return "".join(ch if ch.isprintable() else " " for ch in str(value)).strip()


def _cells(ch):
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in "WF" else 1


def _width(text):
    return sum(map(_cells, text))


def _fit(text, width):
    if width < 1:
        return ""
    if _width(text) <= width:
        return text
    used = 0
    for i, ch in enumerate(text):
        used += _cells(ch)
        if used >= width:
            return text[:i].rstrip() + "…"
    return text


def _pad(text, width):
    text = _fit(text, width)
    return text + " " * (width - _width(text))


def _metrics(data, en):
    values = []
    speed, eta = data.get("speed"), data.get("eta")
    if _number(speed):
        for unit in ("B/s", "KB/s", "MB/s", "GB/s", "TB/s"):
            if speed < 1000:
                break
            speed /= 1000
        values.append(f"{speed:.3g} {unit}")
    if _number(eta):
        values.append(("ETA " if en else "剩余 ") + _clock(eta))
    return values


def _layers(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        done, total = value
        if type(done) is int and type(total) is int and 0 <= done <= total and total > 0:
            return done, total
    return None


def _track(size, fill, tick=None):
    # Solid cells always represent measured work. A dot travels in unused space.
    free = size - fill
    tail = "·" * free
    if tick is not None and free >= 2:
        end = free - 1
        pos = end - abs(end - tick % (2 * end))
        tail = tail[:pos] + "●" + tail[pos+1:]
    return "[" + "█" * fill + tail + "]"


def _component(row, en, width, name_width, download, size=None, tick=None):
    name = _clean(row.get("name", ""))
    pct = row.get("pct")
    layers = _layers(row.get("layers"))
    state = row.get("state", "downloading" if layers or _number(pct) else "waiting")
    status = STATES.get(state, STATES["waiting"])[en]
    detail = _clean(row.get("detail", ""))
    gap = " " if width < 50 else "  "
    if download:
        if size is None:
            size = 8 if width >= 35 else 5
        fill = size if state in COMPLETE else 0
        if layers:
            done, total = layers
            fill = size * done // total
            count = f"{done}/{total}"
            unit = "layers" if en else "层"
            if detail in (count, count + " " + unit, count + unit):
                detail = ""
            room = width - name_width - size - 2 - 3 * len(gap)
            if en and _width(count + status) > room:
                status = {"downloading": "Pulling", "extracting": "Unpack", "verifying": "Check",
                          "building": "Build", "retrying": "Retry"}.get(state, status)
            labels = (count + " " + unit, count) if en else (count + " 层", count + "层", count)
            status = next((label + gap + status for label in labels if _width(label + status) <= room), count)
        elif _number(pct) and pct <= 100 and state not in COMPLETE:
            fill = int(size * pct / 100)
            if state == "downloading":
                status = f"{int(pct):3}%"
        active = state in ("assembling", "downloading", "extracting", "building", "verifying", "starting", "running", "retrying")
        measured = layers or (_number(pct) and pct <= 100)
        bar = _track(size, fill, tick if active and not measured else None)
        if width >= name_width + size + 2 + len(gap) * 2 + _width(status):
            status = bar + gap + status
    line = _pad(name, min(name_width, max(1, width - _width(status) - len(gap)))) + gap + status
    stale = row.get("idle")
    if stale:
        # Keep the measured bar, count and status. Suppress obsolete speed/ETA.
        room = width - _width(line + gap)
        delays = (("Idle " if en else "已等待 ") + _clock(stale), f"+{stale}s")
        label = next((text for text in delays if _width(text) <= room), "")
        if label:
            line += gap + label
    metrics = [] if stale else _metrics(row, en)
    for item in (*metrics, detail):
        if not item:
            continue
        # On small screens prefer whole measurements, never a truncated unit or time.
        room = width - _width(line + gap)
        if _width(item) > room:
            item = item.replace(" / ", "/")
        if _width(item) <= room:
            line += gap + item
        elif item == detail and not download and room > 3:
            line += gap + _fit(item, room)
    return _fit(line.rstrip(), width)


def _rows(event):
    rows = event.get("rows")
    if not isinstance(rows, list):
        return []
    return [r for r in rows if isinstance(r, dict) and isinstance(r.get("state", ""), str)]


def _step(event, en):
    step = event["step"]
    label = f"{step}. {STEPS[step - 1][en]}"
    if step == 5:
        rows = _rows(event)
        if rows:
            done = sum(r.get("state") in COMPLETE for r in rows)
            label += f"  {done}/{len(rows)}"
    return label


def _layout(en, width):
    # The bootstrap uses these same column stops until Python is available.
    wide = width >= 64
    size = 20 if wide else 8 if width >= 38 else 5 if width >= 33 else 3
    column = min(28 if en else 20, max(6, width - size - 11))
    gap = "  " if wide else " "
    return column, size, gap


def _parent(i, state, en, width, rows=(), tick=None):
    column, size, gap = _layout(en, width)
    label = f"{i}. {STEPS[i-1][en]}"
    if en and len(label) > column:
        short = ("System", "Runtime", "Address", "Cogniva", "Downloads", "Deploy", "Workspace", "Services", "Access")
        label = f"{i}. {short[i-1]}"
    status = STATES[state][en]
    fill = size if state == "done" else 0
    if rows:
        done = sum(r.get("state") in COMPLETE for r in rows)
        fill = size * done // len(rows)
        status = f"{done}/{len(rows)} {100 * done // len(rows)}%"
        if any(r.get("state") == "failed" for r in rows):
            status = STATES["failed"][en]
            tick = None
    bar = _track(size, fill, tick if state == "running" else None)
    return _fit(_pad(label, column) + gap + bar + gap + status, width)


def completed(lang="zh", width=80):
    """Nine final rows, emitted only after the installer's last probe succeeds."""
    return [_parent(i, "done", lang == "en", width) for i in range(1, 10)]


def _note(event):
    note = _clean(event.get("note", ""))
    # During downloads the component rows do not show concurrent deployment.
    if event.get("deploying"):return note
    if event.get("rows") and event["step"] in (5, 6, 8) and note in (
        "正在下载组件", "Downloading components", "正在准备部署", "Preparing deployment",
        "正在准备数据库和管理账号", "Preparing database and admin account",
        "正在启动服务", "Starting services", "正在检查服务", "Checking services",
    ):
        return ""
    return note


def _child(row, en, width, tick=None):
    column, size, _ = _layout(en, width)
    indent = 5 if width >= 72 else 4
    if width < 72:
        # Reserve the name and counters before sizing a compact track.
        column = min(14, max(8, width - 17))
        size = min(8 if width < 48 else 12, max(3, width - column - 15))
    return " " * indent + _component(row, en, width - indent, column - indent, True, size, tick)


def render(event, elapsed, lang="zh", width=80, tick=None):
    """The first four steps appear progressively. Later steps include the pending list."""
    en = lang == "en"
    width = max(1, int(width))
    step = event["step"]
    title = "Cogniva · Installing" if en else "知衍 Cogniva · 正在安装"
    timer = _clock(elapsed)
    if _width(title) + len(timer) + 2 > width:
        title = "Installing" if en else "正在安装"
    lines = [_fit(title + "  " + timer, width)]
    rows = _rows(event)
    for i in range(1, (step if step <= 4 else len(STEPS)) + 1):
        if i != step:
            downloads = event.get("downloads", ()) if i == 5 else ()
            lines.append(_parent(i, "done" if i < step else "waiting", en, width, downloads))
            continue
        lines.append(_parent(i, "running", en, width, rows, tick))
        note = _note(event)
        if note or _metrics(event, en):
            lines.append(_fit("   " + "  ".join(filter(None, (note, *_metrics(event, en)))), width))
        if rows:
            lines.extend(_child(row, en, width, tick) for row in rows)
    return lines


def finish(elapsed, url, account, password, reason="", lang="zh", retry_utc=""):
    """Completion text only. The caller controls whether it may supply a password."""
    en = lang == "en"
    lines = []
    if elapsed is not None:
        label = "Cogniva installed    Elapsed " if en else "知衍安装完成    用时 "
        lines.append(label + _clock(elapsed))
    if reason in ("limit", "http"):
        try:
            retry = dt.datetime.strptime(retry_utc, "%Y-%m-%d %H:%M:%S UTC").replace(tzinfo=dt.timezone.utc)
        except ValueError:
            retry = None
        future = retry and retry > dt.datetime.now(dt.timezone.utc)
        if reason == "http" and not future:
            lines.append("HTTP is unencrypted. Enable HTTPS in server settings."
                         if en else "当前使用 HTTP（未加密）。可在服务器设置中启用 HTTPS。")
        elif en:
            next_step = f"Retry HTTPS after {retry_utc}." if future else "Enable HTTPS in server settings."
            lines.append("IP certificate rate limit reached. Using unencrypted HTTP for now. " + next_step)
        else:
            next_step = f"请在 {retry_utc} 后重试 HTTPS。" if future else "可在服务器设置中启用 HTTPS。"
            lines.append("IP 证书申请已达上限，暂用 HTTP（未加密）。" + next_step)
    elif reason == "initial":
        lines.append("IP certificate issuance failed. Using unencrypted HTTP for now. Retry HTTPS in server settings."
                     if en else "IP 证书签发失败，暂用 HTTP（未加密）。可在服务器设置中重试 HTTPS。")
    lines.extend([("Access URL          " if en else "访问地址    ") + _clean(url),
                  ("Admin account       " if en else "管理账号    ") + _clean(account)])
    if password:
        lines.extend([("Temporary password  " if en else "临时密码    ") + _clean(password),
                      "Open the access URL in your browser to complete setup."
                      if en else "请在浏览器中打开访问地址，完成首次设置。"])
    return lines


class _Terminal:
    """The cursor stays at column zero of the last line owned by the display."""
    def __init__(self):
        self.lines = []
        self.columns = 0

    def draw(self, lines, columns):
        old = self.lines
        out = []
        if not old:
            out.append("\x1b[?25l")
        elif self.columns != columns:
            # A resize can reflow old text. Do not move up past our own block.
            out.append("\r\n")
            old = []
        y = max(0, len(old) - 1)
        for i in range(max(len(old), len(lines))):
            text = lines[i] if i < len(lines) else ""
            if i < len(old) and i < len(lines) and text == old[i]:
                continue
            if i < y:
                out.append(f"\x1b[{y - i}A")
            elif i > y:
                down = min(i, len(old) - 1) - y
                if down > 0:
                    out.append(f"\x1b[{down}B")
                if i >= len(old):
                    out.append("\r\n")
            # Overwrite equal-width frames directly, without briefly blanking the line.
            same_width = i < len(old) and _width(old[i]) == _width(text)
            clear = "" if same_width and "●" in text else "\x1b[K"
            out.append("\r" + text + clear + "\r")
            y = i
        last = len(lines) - 1
        if y != last:
            out.append(f"\x1b[{abs(last-y)}" + ("A" if y > last else "B"))
        if out:
            self.lines = lines
            self.columns = columns
            sys.stdout.write("".join(out))
            sys.stdout.flush()

    def close(self):
        if self.lines:
            sys.stdout.write("\x1b[?25h\r\n")
            sys.stdout.flush()


def _read(path):
    try:
        event = json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        return None
    if isinstance(event, dict) and type(event.get("step")) is int and 1 <= event["step"] <= 9:
        return event
    return None


def _frame(event, elapsed, lang, width, height, tick=None):
    full = render(event, elapsed, lang, width, tick)
    if len(full) <= height:
        return full
    step = event["step"]
    current = full[step]
    detail = [line for line in full[step+1:] if line.startswith("  ")]
    if len(detail) + 2 <= height:
        return [full[0], current] + detail
    # On short terminals, keep failed and active components ahead of finished ones.
    rows = _rows(event)
    if rows:
        offset = len(detail) - len(rows)
        def priority(pair):
            state = pair[0].get("state")
            return 0 if state == "failed" else 2 if state in COMPLETE or state in ("waiting", "awaiting_init") else 1
        detail = detail[:offset] + [line for _, line in sorted(zip(rows, detail[offset:]), key=priority)]
        if any(row.get("state") == "failed" for row in rows):
            detail = detail[offset:] + detail[:offset]
    return ([full[0], current] + detail)[:height]


def _summary(event, en, width=80):
    if event["step"] == 9 and event.get("complete") is True:
        return completed("en" if en else "zh", width)
    lines = completed("en" if en else "zh", width)[:event["step"]-1]
    if event["step"] == 6 and event.get("downloads"):
        lines[4] = _parent(5, "running", en, width, event["downloads"])
    lines.append(_parent(event["step"], "running", en, width, _rows(event)))
    rows = _rows(event)
    if event.get("note") and any(row.get("state") == "failed" for row in rows):
        lines.append(_clean(event["note"]))
    for row in rows:
        if row.get("state") == "failed":
            lines.append(_component(row, en, 120, 16, False))
    return lines


def _age(event, now):
    rows = []
    for row in _rows(event):
        changed = row.get("updated")
        if (_number(changed) and now - changed >= 15
                and row.get("state") not in COMPLETE | {"failed", "waiting", "awaiting_init"}):
            row = dict(row, idle=int(now - changed))
        rows.append(row)
    return dict(event, rows=rows)


def _plain(event, previous, en, width):
    # Non-interactive logs retain transitions, not every byte counter or timer tick.
    same = previous and previous["step"] == event["step"]
    before = _rows(previous) if same else []
    lines = []
    if not same or _step(previous, en) != _step(event, en):
        lines.append(_parent(event["step"], "running", en, width, _rows(event)))
    note = _note(event)
    if note and (not same or _note(previous) != note):
        lines.append(note)
    for i, row in enumerate(_rows(event)):
        if (i >= len(before) or bool(before[i].get("idle")) != bool(row.get("idle"))
                or any(row.get(k) != before[i].get(k) for k in ("name", "state"))):
            lines.append(_child(row, en, width))
    if lines:
        print("\n".join(_fit(s, width) for s in lines), flush=True)


def watch(path, elapsed, lang):
    started = time.monotonic()
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    terminal = _Terminal() if sys.stdout.isatty() and os.getenv("TERM") != "dumb" else None
    if terminal and os.getenv("COGNIVA_BOOTSTRAP") == "1":
        # Bash left the cursor on row four. Adopt its completed rows in place.
        terminal.columns = shutil.get_terminal_size().columns
        terminal.lines = [""] + completed(lang, terminal.columns - 1)[:4]
    previous = None
    try:
        while True:
            final = stopping
            event = _read(path) or previous
            if event:
                now = time.monotonic()
                event = _age(event, now)
                columns, rows = shutil.get_terminal_size()
                width, height = max(1, columns - 1), max(1, rows - 1)
                if terminal:
                    if final:
                        summary = _summary(event, lang == "en", width)
                        lines = [_fit(line, width) for line in summary]
                    else:
                        seconds = elapsed + int(now - started)
                        lines = _frame(event, seconds, lang, width, height, int((now - started) * 5))
                    terminal.draw(lines, columns)
                else:
                    if event.get("complete") and not (previous and previous.get("complete")):
                        print("\n".join(completed(lang, width)), flush=True)
                    elif not event.get("complete"):
                        _plain(event, previous, lang == "en", width)
                previous = event
            if final:
                break
            time.sleep(0.2)
    finally:
        if terminal:
            terminal.close()


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5) or sys.argv[1] != "watch":
        raise SystemExit(2)
    lang = sys.argv[4] if len(sys.argv) == 5 else language()
    if lang not in ("zh", "en") or not sys.argv[3].isdecimal():
        raise SystemExit(2)
    sys.stdout.reconfigure(encoding="utf-8")
    watch(Path(sys.argv[2]), int(sys.argv[3]), lang)
