"""TUI loop tests: key handling against a fake job and a fake keyboard."""

import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ghdl.tui import app as app_mod
from ghdl.tui import term


class FakeJob:
    def __init__(self, finished_after=1, running=True):
        self.calls = []
        self.running = running
        self.polls = 0
        self.finished_after = finished_after
        self.state = "running"

    def start(self, background=True):
        self.calls.append(("start", background))
        return self

    def snapshot(self):
        self.polls += 1
        if self.polls >= self.finished_after:
            self.state = "finished"
            self.running = False
        return {
            "repo": "o/r@main", "state": self.state, "strategy": "failover", "pinned": "",
            "files_total": 2, "files_done": 1, "files_skipped": 0, "files_failed": 0,
            "bytes_total": 2048, "bytes_done": 1024, "bytes_skipped": 0,
            "rate": 1024.0, "eta": 1.0, "workers": 2, "queue": 1, "elapsed": 1.0,
            "mirrors": [{"name": "a", "ok": True, "rate": 1000, "range": True, "errors": 0,
                         "served_files": 1, "served_bytes": 1024, "current": True},
                        {"name": "b", "ok": True, "rate": 500, "range": True, "errors": 0,
                         "served_files": 0, "served_bytes": 0, "current": False}],
            "events": [],
        }

    def pause(self):
        self.calls.append(("pause",))
        self.state = "paused"
        return True

    def resume(self):
        self.calls.append(("resume",))
        self.state = "running"
        return True

    def cancel(self):
        self.calls.append(("cancel",))
        self.state = "stopped"
        self.running = False
        return True

    def retry_failed(self):
        self.calls.append(("retry",))
        return 2

    def switch_mirror(self, name):
        self.calls.append(("switch", name))

    def set_strategy(self, strategy):
        self.calls.append(("strategy", strategy))

    def add_mirror(self, name, template):
        self.calls.append(("add_mirror", name, template))
        return type("M", (), {"name": name or "custom-1"})()

    def files_count(self, status="", search=""):
        return 2

    def files_page(self, offset=0, limit=20, status="", search="", sort="path"):
        rows = [{"path": "a/x.pdf", "status": "failed", "size": 10, "attempts": 1,
                 "error": "timeout", "mirror": "a"},
                {"path": "b/y.pdf", "status": "done", "size": 20, "attempts": 1,
                 "error": "", "mirror": "b"}]
        return len(rows), rows[offset:offset + limit]

    def file_detail(self, path):
        return {"path": path, "status": "failed", "size": 10, "attempts": 1,
                "error": "timeout", "mirror": "a"}

    def log_lines(self, limit=2000):
        return ["line one", "line two"]

    def retry_file(self, path):
        self.calls.append(("retry_file", path))
        return True

    def set_workers(self, value):
        self.calls.append(("workers", value))
        return value


class FakeCaps:
    tty = vt = utf8 = True
    color = False
    width = 80
    height = 24
    usable = True


class ScriptedReader:
    """KeyReader replacement: hands out one scripted key per poll."""

    script = []

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read_keys(self):
        if not ScriptedReader.script:
            return []
        return [ScriptedReader.script.pop(0)]

    def has_input(self):
        return bool(ScriptedReader.script)


class AppTest(unittest.TestCase):
    def setUp(self):
        self._real_reader = term.KeyReader
        term.KeyReader = ScriptedReader
        self.stream = io.StringIO()

    def tearDown(self):
        term.KeyReader = self._real_reader

    def _app(self, job, keys):
        ScriptedReader.script = list(keys)
        return app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)

    def test_enters_and_leaves_alternate_screen(self):
        job = FakeJob(finished_after=0, running=False)
        self._app(job, ["q"]).run()
        out = self.stream.getvalue()
        self.assertIn(term.ENTER_ALT, out)
        self.assertIn(term.LEAVE_ALT, out)
        self.assertIn(("start", True), job.calls)

    def test_pause_then_resume(self):
        job = FakeJob(finished_after=99)
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("p", job.snapshot())
        app._handle("p", job.snapshot())
        self.assertIn(("pause",), job.calls)
        self.assertIn(("resume",), job.calls)

    def test_picker_switches_mirror(self):
        job = FakeJob()
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("s", job.snapshot())
        self.assertEqual(app.ui.page, "picker")
        app._handle("down", job.snapshot())
        app._handle("enter", job.snapshot())
        self.assertIn(("switch", "b"), job.calls)
        self.assertEqual(app.ui.page, "dashboard")

    def test_picker_cancel_keeps_page(self):
        job = FakeJob()
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("s", job.snapshot())
        app._handle("esc", job.snapshot())
        self.assertEqual(app.ui.page, "dashboard")
        self.assertFalse([c for c in job.calls if c[0] == "switch"])

    def test_files_page_navigation_and_search(self):
        job = FakeJob()
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("f", job.snapshot())
        self.assertEqual(app.ui.page, "files")
        app._handle("/", job.snapshot())
        self.assertEqual(app.ui.input_mode, "search")
        for key in "pdf":
            app._handle(key, job.snapshot())
        self.assertEqual(app.ui.search_buffer, "pdf")
        app._handle("enter", job.snapshot())
        self.assertEqual(app.ui.files_search, "pdf")
        self.assertEqual(app.ui.input_mode, "")
        app._handle("F", job.snapshot())
        self.assertEqual(app.ui.files_status, "failed")
        app._handle("A", job.snapshot())
        self.assertEqual(app.ui.files_status, "")
        app._handle("esc", job.snapshot())
        self.assertEqual(app.ui.page, "dashboard")

    def test_add_mirror_from_picker(self):
        job = FakeJob()
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("s", job.snapshot())
        app._handle("a", job.snapshot())
        self.assertEqual(app.ui.input_mode, "mirror")
        for key in "mine=https://x.example/{path}":
            app._handle(key, job.snapshot())
        app._handle("enter", job.snapshot())
        self.assertEqual(job.calls[-1][0], "add_mirror")
        self.assertEqual(job.calls[-1][1], "mine")
        self.assertIn("{path}", job.calls[-1][2])
        self.assertEqual(app.ui.input_mode, "")

    def test_log_page_scroll(self):
        job = FakeJob()
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("l", job.snapshot())
        self.assertEqual(app.ui.page, "log")
        app._handle("down", job.snapshot())
        self.assertEqual(app.ui.log_offset, 1)
        app._handle("g", job.snapshot())
        self.assertEqual(app.ui.log_offset, 0)
        app._handle("esc", job.snapshot())
        self.assertEqual(app.ui.page, "dashboard")

    def test_retry_failed(self):
        job = FakeJob()
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("r", job.snapshot())
        self.assertIn(("retry",), job.calls)

    def test_cancel_needs_two_presses(self):
        job = FakeJob(finished_after=99)
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("x", job.snapshot())
        self.assertNotIn(("cancel",), job.calls)
        app._handle("x", job.snapshot())
        self.assertIn(("cancel",), job.calls)

    def test_quit_while_running_needs_confirmation(self):
        job = FakeJob(finished_after=99)
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("q", job.snapshot())
        self.assertFalse(app._quit)
        app._handle("q", job.snapshot())
        self.assertTrue(app._quit)

    def test_worker_keys(self):
        job = FakeJob(finished_after=99)
        app = app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("+", job.snapshot())
        app._handle("-", job.snapshot())
        app._handle("0", job.snapshot())
        self.assertEqual([call[0] for call in job.calls if call[0] == "workers"],
                         ["workers", "workers", "workers"])

    def test_language_toggle(self):
        app = app_mod.TuiApp(FakeJob(), FakeCaps(), refresh=0.0, stream=self.stream)
        self.assertEqual(app.lang, "zh")          # Chinese is the default
        app._handle("t", FakeJob().snapshot())
        self.assertEqual(app.lang, "en")
        app._handle("t", FakeJob().snapshot())
        self.assertEqual(app.lang, "zh")

    def test_help_page_toggle(self):
        app = app_mod.TuiApp(FakeJob(), FakeCaps(), refresh=0.0, stream=self.stream)
        app._handle("?", FakeJob().snapshot())
        self.assertEqual(app.ui.page, "help")
        app._handle("?", FakeJob().snapshot())
        self.assertEqual(app.ui.page, "dashboard")

    def test_not_a_tty_falls_back_to_plain_run(self):
        job = FakeJob(finished_after=0, running=False)

        class NoTty(FakeCaps):
            tty = False
            usable = False

        app_mod.TuiApp(job, NoTty(), stream=self.stream).run()
        self.assertIn(("start", False), job.calls)
        self.assertEqual(self.stream.getvalue(), "")


class LanguageStateTest(unittest.TestCase):
    def test_roundtrip(self):
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "state.json")
            with mock.patch.object(app_mod, "_state_path", return_value=target):
                app_mod.save_lang("zh")
                self.assertEqual(app_mod.load_lang(), "zh")
                app_mod.save_lang("en")
                self.assertEqual(app_mod.load_lang(), "en")

    def test_missing_file_falls_back(self):
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(app_mod, "_state_path",
                                   return_value=os.path.join(tmp, "nope.json")):
                self.assertEqual(app_mod.load_lang(), "zh")


class KeyRoutingTest(unittest.TestCase):
    """Regression tests for keys that used to be swallowed.

    The old loop entered a separate "waiting for exit" state once the download
    finished, and that state only recognised q/enter/esc/?.  A fast repository
    therefore looked like it had a dead keyboard: s, t, f and l did nothing.
    """

    def setUp(self):
        self.stream = io.StringIO()

    def _app(self, state="finished"):
        job = FakeJob(finished_after=0, running=state in ("running", "paused"))
        job.state = state
        return app_mod.TuiApp(job, FakeCaps(), refresh=0.0, stream=self.stream), job

    def test_navigation_keys_work_after_finishing(self):
        for key, expected in (("s", "picker"), ("f", "files"), ("l", "log"), ("?", "help")):
            app, job = self._app("finished")
            app._handle(key, job.snapshot())
            self.assertEqual(app.ui.page, expected, key)

    def test_language_key_works_after_finishing(self):
        app, job = self._app("finished")
        app._handle("t", job.snapshot())
        self.assertEqual(app.lang, "en")

    def test_language_and_help_work_from_any_page(self):
        app, job = self._app("running")
        app.ui.page = "log"
        app._handle("t", job.snapshot())
        self.assertEqual(app.lang, "en")
        app._handle("?", job.snapshot())
        self.assertEqual(app.ui.page, "help")

    def test_d_returns_from_every_page(self):
        for page in ("files", "log", "help", "picker"):
            app, job = self._app("running")
            app.ui.page = page
            app._handle("d", job.snapshot())
            self.assertEqual(app.ui.page, "dashboard", page)

    def test_worker_keys_work_from_files_page(self):
        app, job = self._app("running")
        app.ui.page = "files"
        app._handle("+", job.snapshot())
        self.assertIn(("workers", 10), job.calls)   # FakeJob reports 2 workers

    def test_escape_on_dashboard_does_not_cancel(self):
        app, job = self._app("running")
        app._handle("esc", job.snapshot())
        self.assertFalse(app._quit)
        self.assertNotIn(("cancel",), job.calls)

    def test_escape_walks_back_one_page(self):
        app, job = self._app("running")
        app.ui.page = "details"
        app._handle("esc", job.snapshot())
        self.assertEqual(app.ui.page, "files")
        app._handle("esc", job.snapshot())
        self.assertEqual(app.ui.page, "dashboard")

    def test_pause_is_ignored_when_finished(self):
        app, job = self._app("finished")
        app._handle("p", job.snapshot())
        self.assertNotIn(("pause",), job.calls)

    def test_quit_is_immediate_when_finished(self):
        app, job = self._app("finished")
        app._handle("q", job.snapshot())
        self.assertTrue(app._quit)

    def test_cancel_reports_when_nothing_runs(self):
        app, job = self._app("finished")
        app._handle("x", job.snapshot())
        self.assertNotIn(("cancel",), job.calls)

    def test_messages_expire(self):
        app, job = self._app("running")
        app._say("hello")
        app._message_at -= app_mod.MESSAGE_TTL + 1
        app._handle("z", job.snapshot())      # unknown key clears the message
        self.assertEqual(app.ui.message, "")


class KeyParseTest(unittest.TestCase):
    def test_arrow_sequences(self):
        self.assertEqual(term.parse_keys(b"\x1b[A"), ["up"])
        self.assertEqual(term.parse_keys(b"\x1b[B"), ["down"])
        self.assertEqual(term.parse_keys(b"\x1b[5~"), ["pgup"])

    def test_plain_characters(self):
        self.assertEqual(term.parse_keys(b"pq"), ["p", "q"])
        self.assertEqual(term.parse_keys(b"\r"), ["enter"])
        self.assertEqual(term.parse_keys(b"\x03"), ["ctrlc"])

    def test_utf8_paste(self):
        self.assertEqual(term.parse_keys("中".encode("utf-8")), ["中"])

    def test_lone_escape(self):
        self.assertEqual(term.parse_keys(b"\x1b"), ["esc"])


if __name__ == "__main__":
    unittest.main()
