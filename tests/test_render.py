"""Renderer tests: layout, width, ASCII fallback, diffing."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ghdl.paths import display_width
from ghdl.tui import i18n
from ghdl.tui.render import Ui, diff, render, render_help


class Caps:
    def __init__(self, width=80, height=24, utf8=True, color=False, tty=True, vt=True):
        self.width = width
        self.height = height
        self.utf8 = utf8
        self.color = color
        self.tty = tty
        self.vt = vt


def snapshot(**overrides):
    base = {
        "repo": "plainfate/Prolet@master",
        "state": "running",
        "strategy": "failover",
        "pinned": "",
        "files_total": 8378,
        "files_done": 1200,
        "files_skipped": 200,
        "files_failed": 2,
        "bytes_total": 20 * 1024**3,
        "bytes_done": 5 * 1024**3,
        "bytes_skipped": 1 * 1024**3,
        "rate": 9.1 * 1024**2,
        "eta": 1500.0,
        "workers": 64,
        "queue": 812,
        "elapsed": 600.0,
        "mirrors": [
            {"name": "gh-proxy.org", "ok": True, "rate": 149 * 1024, "range": True,
             "errors": 0, "served_files": 100, "served_bytes": 1024**3, "current": True},
            {"name": "gh-proxy.com", "ok": True, "rate": 122 * 1024, "range": True,
             "errors": 1, "served_files": 0, "served_bytes": 0, "current": False},
            {"name": "direct", "ok": False, "rate": 0, "range": False,
             "errors": 3, "served_files": 0, "served_bytes": 0, "current": False},
        ],
        "events": [
            {"t": 1700000000, "kind": "file_done",
             "fields": {"path": "A/长文件名.pdf", "size": 1024**2, "mirror": "gh-proxy.org"}},
            {"t": 1700000001, "kind": "file_failed",
             "fields": {"path": "B/bad.pdf", "error": "timeout"}},
        ],
    }
    base.update(overrides)
    return base


class LayoutTest(unittest.TestCase):
    def test_exact_dimensions(self):
        caps = Caps()
        lines = render(snapshot(), caps, Ui())
        self.assertEqual(len(lines), 24)
        for line in lines:
            self.assertEqual(display_width(line), 80)

    def test_narrow_terminal(self):
        caps = Caps(width=40, height=12)
        lines = render(snapshot(), caps, Ui())
        self.assertEqual(len(lines), 12)
        for line in lines:
            self.assertEqual(display_width(line), 40)

    def test_ascii_fallback_has_no_wide_glyphs(self):
        caps = Caps(utf8=False)
        lines = render(snapshot(), caps, Ui())
        text = "\n".join(lines)
        for glyph in ("█", "░", "▶", "✓", "✗", "…", "─"):
            self.assertNotIn(glyph, text)

    def test_zh_labels_render(self):
        lines = render(snapshot(), Caps(), Ui(lang="zh"))
        self.assertTrue(any("镜像" in line or "文件" in line for line in lines))

    def test_progress_bar_reflects_fraction(self):
        caps = Caps()
        lines = render(snapshot(bytes_done=0, bytes_skipped=0), caps, Ui())
        self.assertIn("0.0%", lines[1])
        lines = render(snapshot(bytes_done=20 * 1024**3, bytes_skipped=0), caps, Ui())
        self.assertIn("100.0%", lines[1])

    def test_mirror_rows_mark_current(self):
        lines = render(snapshot(), Caps(), Ui())
        current = [line for line in lines if "gh-proxy.org" in line and "▶" in line]
        self.assertTrue(current)

    def test_narrow_hides_extra_columns(self):
        caps = Caps(width=50, height=14)
        lines = render(snapshot(), caps, Ui())
        self.assertFalse(any("queue" in line for line in lines))

    def test_message_line(self):
        lines = render(snapshot(), Caps(), Ui(message="press q again"))
        self.assertTrue(any("press q again" in line for line in lines))


class HelpTest(unittest.TestCase):
    def test_help_page(self):
        caps = Caps()
        lines = render_help(caps, Ui())
        self.assertEqual(len(lines), 24)
        self.assertTrue(any("switch" in line for line in lines))

    def test_help_in_chinese(self):
        lines = render_help(Caps(), Ui(lang="zh"))
        self.assertTrue(any("切" in line for line in lines))

    def test_help_wraps_on_narrow_terminals(self):
        lines = render_help(Caps(width=40, height=30), Ui())
        for line in lines:
            self.assertLessEqual(display_width(line), 40)
        # the wrapped help must still mention every key
        text = "\n".join(lines)
        for key in ("switch", "pause", "cancel", "retry"):
            self.assertIn(key, text)

    def test_both_languages_have_every_key(self):
        self.assertEqual(len(i18n.STRINGS["en"]["help.body"]), len(i18n.STRINGS["zh"]["help.body"]))
        for key in i18n.STRINGS["en"]:
            self.assertIn(key, i18n.STRINGS["zh"], key)


class PageTest(unittest.TestCase):
    def test_files_page(self):
        caps = Caps()
        data = {"total": 2, "files": [
            {"path": "a/x.pdf", "status": "failed", "size": 10, "attempts": 1,
             "error": "timeout", "mirror": "a"},
            {"path": "b/y.pdf", "status": "done", "size": 20, "attempts": 1,
             "error": "", "mirror": "b"}]}
        lines = render(snapshot(), caps, Ui(page="files"), data)
        self.assertEqual(len(lines), 24)
        for line in lines:
            self.assertEqual(display_width(line), 80)
        self.assertTrue(any("x.pdf" in line for line in lines))

    def test_files_page_search_prompt(self):
        caps = Caps()
        lines = render(snapshot(), caps, Ui(page="files", input_mode="search",
                                            search_buffer="pd"), {"total": 0, "files": []})
        self.assertTrue(any("/pd" in line for line in lines))

    def test_log_page(self):
        lines = render(snapshot(), Caps(), Ui(page="log"), {"log": ["a", "b", "c"]})
        self.assertEqual(len(lines), 24)
        self.assertTrue(any("a" == line.strip() or "a" in line for line in lines))

    def test_picker_page_marks_current(self):
        lines = render(snapshot(), Caps(), Ui(page="picker", picker_index=1),
                       {})
        self.assertTrue(any("(in use)" in line for line in lines))

    def test_picker_prompt(self):
        lines = render(snapshot(), Caps(), Ui(page="picker", input_mode="mirror",
                                              search_buffer="mine=https://x/{path}"), {})
        self.assertTrue(any("new mirror" in line for line in lines))

    def test_details_page(self):
        lines = render(snapshot(), Caps(), Ui(page="details"),
                       {"detail": {"path": "a/b.pdf", "status": "failed", "size": 1024,
                                   "attempts": 2, "error": "timeout", "mirror": "a"}})
        self.assertTrue(any("a/b.pdf" in line for line in lines))
        self.assertTrue(any("timeout" in line for line in lines))

    def test_narrow_files_page(self):
        caps = Caps(width=40, height=12)
        lines = render(snapshot(), caps, Ui(page="files"),
                       {"total": 1, "files": [{"path": "a/very-long-name.pdf",
                                               "status": "done", "size": 1}]})
        for line in lines:
            self.assertEqual(display_width(line), 40)


class DiffTest(unittest.TestCase):
    def test_only_changed_rows(self):
        before = ["a", "b", "c"]
        after = ["a", "X", "c"]
        self.assertEqual(diff(before, after), [(2, "X")])

    def test_growing_frame(self):
        self.assertEqual(diff(["a"], ["a", "b"]), [(2, "b")])


if __name__ == "__main__":
    unittest.main()
