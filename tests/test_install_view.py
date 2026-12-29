"""Terminal regression checks using synthetic counters and an in-memory output stream."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ops"))
import install_view as view


class InstallerView(unittest.TestCase):
    def setUp(self):
        self.event = dict(step=5, rows=[
            dict(name="OpenViking", state="extracting", layers=[3, 7], updated=100),
            dict(name="BGE", state="downloading", pct=57, updated=100, speed=1000000, eta=13),
            dict(name="Caddy", state="waiting"),
            dict(name="Hermes", state="cached"),
        ])

    def test_independent_units_and_fixed_tracks(self):
        for width in (32, 40, 80):
            lines = view.render(self.event, 353, width=width)
            self.assertIn("05:53", lines[0])
            self.assertTrue(any("1/4" in s for s in lines))
            layers, byte, waiting, cached = lines[6:10]
            self.assertIn("3/7", layers)
            self.assertIn("解压中", layers)
            self.assertNotIn("%", layers)
            self.assertIn("57%", byte)
            self.assertIn("等待", waiting)
            self.assertNotIn("█", waiting)
            size = cached.count("█")
            self.assertGreater(size, 0)
            self.assertEqual(layers.count("█"), size * 3 // 7)
            self.assertEqual(waiting.count("·"), size)

    def test_stale_row_and_recovery(self):
        before = view.render(view._age(self.event, 114.9), 40)
        stalled = view.render(view._age(self.event, 115), 41)
        self.assertIn("MB/s", before[7])
        self.assertNotIn("MB/s", stalled[7])
        self.assertNotIn("剩余", stalled[7])
        self.assertIn("已等待 00:15", stalled[7])
        self.assertIn("57%", stalled[7])
        self.assertIn("3/7 层", stalled[6])
        self.event["rows"][1]["updated"] = 116
        current = view.render(view._age(self.event, 117), 43)
        self.assertEqual(before[7], current[7])

    def test_dumb_only_emits_transitions(self):
        first = view._age(self.event, 100)
        self.event["rows"][1] = dict(self.event["rows"][1], pct=58)
        second = view._age(self.event, 102)
        self.event["rows"][1] = dict(self.event["rows"][1], state="done")
        last = view._age(self.event, 103)
        output = io.StringIO()
        with redirect_stdout(output):
            view._plain(first, None, False, 80)
            view._plain(second, first, False, 80)
            view._plain(last, second, False, 80)
        text = output.getvalue()
        self.assertEqual(text.count("BGE"), 2)
        self.assertEqual(text.count("OpenViking"), 1)
        self.assertIn("已完成", text)
        self.assertNotIn("\x1b", text)

    def test_changes_redraw_one_line(self):
        terminal = view._Terminal()
        output = io.StringIO()
        with redirect_stdout(output):
            terminal.draw(view.render(self.event, 1), 80)
            start = output.tell()
            self.event["rows"][0]["layers"] = [4, 7]
            terminal.draw(view.render(self.event, 1), 80)
            terminal.close()
        update = output.getvalue()[start:]
        self.assertEqual(update.count("\x1b[K"), 1)
        self.assertIn("4/7", update)
        self.assertNotIn("BGE", update)
        self.assertTrue(update.endswith("\x1b[?25h\r\n"))

    def test_all_steps_have_aligned_tracks_and_inline_children(self):
        for lang in ("zh", "en"):
            for width in (31, 32, 40, 58, 63, 80):
                for step in range(1, 10):
                    frame = view.render(dict(step=step), 12, lang, width)
                    self.assertEqual(len(frame), 1 + (step if step <= 4 else 9))
                    self.assertEqual(len({view._width(line.split("[")[0]) for line in frame[1:]}), 1)
                    self.assertTrue(all("[" in line and view._width(line) <= width for line in frame[1:]))
                final = view.completed(lang, width)
                self.assertNotIn("…", "".join(final))
                self.assertEqual(view._summary(dict(step=9, complete=True), lang=="en", width), final)
                self.assertTrue(all("█" in line for line in final))
        rows = [dict(name="Image", state="cached")] * 5 + [dict(name="Next", state="building")] * 3
        frame = view.render(dict(step=5, rows=rows), 353)
        self.assertIn("5/8 62%", frame[5])
        self.assertTrue(all(line.startswith("  ") and "[" in line for line in frame[6:14]))
        self.assertNotIn("█",frame[13])
        self.assertTrue(frame[14].startswith("6."))
        self.assertNotIn("Image", "".join(view.render(dict(step=6), 354)))

    def test_small_watch_and_interrupted_summary(self):
        event = dict(step=8, rows=[dict(name="Service", state="ready")] * 8 +
                     [dict(name="BGE", state="failed")])
        frame = view._frame(event, 353, "zh", 31, 6)
        self.assertIn("05:53", frame[0])
        self.assertIn("8. 检查服务", frame[1])
        self.assertIn("失败", frame[2])
        summary = view._summary(event, False)
        self.assertEqual([line[:2] for line in summary[:8]], [f"{n}." for n in range(1,9)])
        self.assertIn("失败", summary[-1])
        self.assertNotIn("9.", "".join(summary))
        self.assertNotIn("已完成", summary[7])

    def test_parent_child_tracks_and_parallel_notes(self):
        for lang in ("zh", "en"):
            for width in (79, 80, 100):
                for step, note in ((5, "正在启动服务"), (6, "Starting services"), (8, "正在检查服务")):
                    event = dict(self.event, step=step, note=note)
                    lines = view.render(event, 229, lang, width)
                    def track(line):
                        return tuple(view._width(line.partition(c)[0]) for c in "[]")
                    for child in lines[step+1:step+5]:
                        self.assertTrue(child.startswith("     "))
                        self.assertEqual(track(child), track(lines[step]))
                    self.assertNotIn(note, lines[step+1])
                    self.assertIn("3/7", lines[step+1])
                    self.assertIn("57%", lines[step+2])
        event = dict(step=8, note="部分服务尚未就绪", rows=[dict(name="BGE", state="failed")])
        self.assertIn("部分服务尚未就绪", "".join(view.render(event, 12)))
        self.assertIn("正在检查服务", "".join(view.render(dict(step=8, note="正在检查服务"), 10)))

    def test_wait_motion_only_on_live_tracks(self):
        for lang in ("zh", "en"):
            for width in (31, 39, 79):
                for step in range(1,10):
                    frames = [view._frame(dict(step=step), 1, lang, width, 24, t) for t in range(4)]
                    self.assertGreater(len({f[step] for f in frames}), 2)
                    for frame in frames:
                        self.assertEqual("".join(frame).count("●"), 1)
                        self.assertNotIn("%", frame[step])
                        self.assertNotIn("█", frame[step])
                        self.assertTrue(all(view._width(line) <= width for line in frame))
        self.event["rows"].append(dict(name="Paperclip", state="building"))
        before, after = [view._frame(self.event, 12, "en", 79, 24, t) for t in (1, 2)]
        self.assertEqual(before[6:10], after[6:10])
        self.assertIn("57%", after[7])
        self.assertIn("3/7", after[6])
        self.assertIn("●", after[10])
        self.assertNotIn("●", "".join(view._summary(self.event, True)))
        out = io.StringIO()
        with redirect_stdout(out):
            term = view._Terminal()
            term.draw(before, 80)
            start = out.tell()
            term.draw(after, 80)
        delta = out.getvalue()[start:]
        self.assertEqual(delta.count("●"), 2)
        self.assertNotIn("BGE", delta)
        self.assertNotIn("\x1b[K", delta)
        self.assertNotIn("\n", delta)

    def test_short_terminal_retains_active_task(self):
        event = dict(step=8, rows=[dict(name="Done",state="ready")]*6 +
                     [dict(name="Hermes",state="verifying")])
        frame = view._frame(event, 30, "en", 31, 4, 1)
        self.assertIn("Hermes", frame[2])
        self.assertIn("●", frame[2])
