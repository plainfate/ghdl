"""The interactive loop: read keys, poll the job, redraw what changed.

Key handling is layered on purpose:

1. the line editor, when a prompt is open;
2. **global** keys that must work on every page (`q`, `x`, `?`, `t`, `+`/`-`,
   `f`, `l`, `d`, `s`, `esc`);
3. page-specific keys (scrolling, filters, picker selection);
4. dashboard-only keys (`p`, `S`, `r`).

Getting this order wrong is what made `s` and `t` look dead after a download
finished: the old code had a separate "waiting for exit" loop that only
recognised `q`/`enter`/`esc`/`?`.
"""

from __future__ import annotations

import json
import os
import sys
import time

from . import i18n, render, term
from .. import config as config_mod

# How long a status message stays on screen.
MESSAGE_TTL = 6.0


def _state_path() -> str:
    return os.path.join(os.path.dirname(str(config_mod.user_config_path())), "state.json")


def load_lang(default: str = "zh") -> str:
    """Remember the last language the user picked (en/zh)."""
    try:
        with open(_state_path(), encoding="utf-8") as handle:
            lang = json.load(handle).get("lang")
        return lang if lang in ("en", "zh") else default
    except (OSError, ValueError):
        return default


def save_lang(lang: str) -> None:
    path = _state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"lang": lang}, handle)
    except OSError:
        pass


class TuiApp:
    def __init__(self, job, caps=None, lang: str = "zh", title: str = "",
                 refresh: float = 0.5, stream=None, exit_after: float = 0.0):
        self.job = job
        self.caps = caps or term.detect()
        self.lang = lang if lang in ("en", "zh") else "zh"
        self.title = title
        self.refresh = refresh
        self.stream = stream or sys.stdout
        self.ui = render.Ui(lang=self.lang)
        self._previous: list[str] = []
        self._spark: list[float] = []
        self._quit = False
        self._reader: term.KeyReader | None = None
        self.exit_after = exit_after
        self._message_at = 0.0
        self._finished_at = 0.0
        self._done_announced = False

    # -- terminal ---------------------------------------------------------
    def _write(self, text: str) -> None:
        self.stream.write(text)
        self.stream.flush()

    def _enter(self) -> None:
        self._write(term.ENTER_ALT + term.HIDE_CURSOR + term.CLEAR)

    def _leave(self) -> None:
        self._write(term.SHOW_CURSOR + term.LEAVE_ALT)

    def _draw(self, frame: list[str]) -> None:
        changes = render.diff(self._previous, frame)
        if not changes:
            return
        chunks = []
        for row, text in changes:
            chunks.append("\x1b[%d;1H%s\x1b[K" % (row, text))
        self._write("".join(chunks))
        self._previous = list(frame)

    # -- helpers ----------------------------------------------------------
    def _say(self, text: str) -> None:
        self.ui.message = text
        self._message_at = time.time()

    def _page_size(self) -> int:
        return max(1, self.caps.height - 3)

    def _data(self) -> dict:
        page = self.ui.page
        if page == "files":
            total, rows = self.job.files_page(
                self.ui.files_offset, self._page_size(), self.ui.files_status,
                self.ui.files_search, self.ui.files_sort)
            return {"total": total, "files": rows}
        if page == "log":
            return {"log": self.job.log_lines(2000)}
        if page == "details":
            return {"detail": self.job.file_detail(self.ui.detail)}
        return {}

    # -- line editor ------------------------------------------------------
    def _handle_input(self, key: str) -> None:
        """One line editor for both the search box and the add-mirror prompt."""
        if key == "esc":
            self.ui.input_mode = ""
            self.ui.search_buffer = ""
            return
        if key == "backspace":
            self.ui.search_buffer = self.ui.search_buffer[:-1]
            return
        if key == "enter":
            text = self.ui.search_buffer.strip()
            if self.ui.input_mode == "search":
                self.ui.files_search = text
                self.ui.files_offset = 0
                self.ui.files_selected = 0
            else:
                name, _, template = text.partition("=")
                if not template:
                    name, template = "", text
                try:
                    mirror = self.job.add_mirror(name.strip(), template.strip())
                    self._say("added %s" % mirror.name)
                    self.ui.picker_index = len(self.job.snapshot()["mirrors"]) - 1
                except Exception as exc:      # noqa: BLE001 - show it, do not crash
                    self._say("add failed: %s" % str(exc)[:80])
            self.ui.input_mode = ""
            self.ui.search_buffer = ""
            return
        if len(key) == 1 and key.isprintable():
            self.ui.search_buffer += key

    # -- page handlers ----------------------------------------------------
    def _move(self, delta: int, total: int) -> None:
        size = self._page_size()
        self.ui.files_offset = max(0, min(self.ui.files_offset + delta,
                                          max(0, total - size)))
        self.ui.files_selected = max(0, min(self.ui.files_selected + delta,
                                            max(0, total - 1)))

    def _handle_files(self, key: str) -> None:
        total = self.job.files_count(self.ui.files_status, self.ui.files_search)
        if key in ("up", "k"):
            self._move(-1, total)
        elif key in ("down", "j"):
            self._move(1, total)
        elif key == "pgup":
            self._move(-self._page_size(), total)
        elif key == "pgdn":
            self._move(self._page_size(), total)
        elif key == "home":
            self.ui.files_offset = 0
            self.ui.files_selected = 0
        elif key == "end":
            self.ui.files_offset = max(0, total - self._page_size())
            self.ui.files_selected = max(0, total - 1)
        elif key == "/":
            self.ui.input_mode = "search"
            self.ui.search_buffer = self.ui.files_search
        elif key == "F":
            self.ui.files_status = "" if self.ui.files_status == "failed" else "failed"
            self.ui.files_offset = 0
            self.ui.files_selected = 0
        elif key == "D":
            self.ui.files_status = "" if self.ui.files_status == "pending" else "pending"
            self.ui.files_offset = 0
            self.ui.files_selected = 0
        elif key == "A":
            self.ui.files_status = ""
            self.ui.files_offset = 0
        elif key == "o":
            order = ["path", "size", "status"]
            self.ui.files_sort = order[(order.index(self.ui.files_sort) + 1) % len(order)]
            self.ui.files_offset = 0
        elif key in ("enter", "r") and total:
            _, rows = self.job.files_page(self.ui.files_selected, 1, self.ui.files_status,
                                          self.ui.files_search, self.ui.files_sort)
            if not rows:
                self._say(i18n.t(self.lang, "msg.no_selection"))
                return
            path = rows[0]["path"]
            if key == "enter":
                self.ui.detail = path
                self.ui.page = "details"
            else:
                self.job.retry_file(path)
                self._say(i18n.t(self.lang, "msg.requeued_one", path=path[:50]))

    def _handle_log(self, key: str) -> None:
        if key in ("up", "k"):
            self.ui.log_offset = max(0, self.ui.log_offset - 1)
        elif key in ("down", "j"):
            self.ui.log_offset += 1
        elif key == "pgup":
            self.ui.log_offset = max(0, self.ui.log_offset - self._page_size())
        elif key == "pgdn":
            self.ui.log_offset += self._page_size()
        elif key == "g":
            self.ui.log_offset = 0
        elif key == "G":
            self.ui.log_offset = 10**9

    def _handle_picker(self, key: str, snapshot: dict) -> None:
        mirrors = snapshot["mirrors"]
        if key in ("up", "k"):
            self.ui.picker_index = max(0, self.ui.picker_index - 1)
        elif key in ("down", "j"):
            self.ui.picker_index = max(0, min(len(mirrors) - 1, self.ui.picker_index + 1))
        elif key == "enter" and mirrors:
            index = max(0, min(self.ui.picker_index, len(mirrors) - 1))
            name = mirrors[index]["name"]
            self.job.switch_mirror(name)
            self._say(i18n.t(self.lang, "msg.pinned", name=name))
            self.ui.page = "dashboard"
        elif key == "a":
            self.ui.input_mode = "mirror"
            self.ui.search_buffer = ""

    # -- key dispatch -----------------------------------------------------
    def _go_back(self) -> None:
        """`esc` never cancels a download; it only walks up the page stack."""
        if self.ui.page == "details":
            self.ui.page = "files"
        elif self.ui.page in ("files", "log", "picker", "help"):
            self.ui.page = "dashboard"

    def _handle(self, key: str, snapshot: dict) -> None:
        if self.ui.input_mode:
            self._handle_input(key)
            return

        running = snapshot["state"] in ("running", "paused", "cancelling")

        # --- 1. global keys, available on every page ---------------------
        if key == "ctrlc":
            if running:
                self.job.cancel()
            self._quit = True
            return
        if key == "q":
            if running and self.ui.confirm != "quit":
                self.ui.confirm = "quit"
                self._say(i18n.t(self.lang, "msg.confirm_quit"))
                return
            self._quit = True
            return
        if key == "x":
            if not running:
                self._say(i18n.t(self.lang, "msg.not_running"))
                return
            if self.ui.confirm == "cancel":
                self.job.cancel()
                self.ui.confirm = ""
                self._say(i18n.t(self.lang, "msg.cancelled"))
            else:
                self.ui.confirm = "cancel"
                self._say(i18n.t(self.lang, "msg.confirm_cancel"))
            return
        self.ui.confirm = ""

        if key in ("?", "h"):
            self.ui.page = "dashboard" if self.ui.page == "help" else "help"
            return
        if key == "t":
            self.lang = "zh" if self.lang == "en" else "en"
            self.ui.lang = self.lang
            self.ui.message = ""
            save_lang(self.lang)
            return
        if key in ("+", "=", "-", "0"):
            current = snapshot["workers"]
            if key in ("+", "="):
                target = self.job.set_workers(current + 8)
            elif key == "-":
                target = self.job.set_workers(current - 8)
            else:
                target = self.job.set_workers(8)
            self._say("%s: %d" % (i18n.t(self.lang, "workers"), target))
            return
        if key == "d":
            self.ui.page = "dashboard"
            return
        if key == "f":
            self.ui.page = "files"
            return
        if key == "l":
            self.ui.page = "log"
            return
        if key == "s":
            self.ui.page = "picker"
            self.ui.picker_index = 0
            return
        if key == "esc":
            self._go_back()
            return

        # --- 2. page-specific keys --------------------------------------
        if self.ui.page == "picker":
            self._handle_picker(key, snapshot)
            return
        if self.ui.page == "files":
            self._handle_files(key)
            return
        if self.ui.page == "log":
            self._handle_log(key)
            return
        if self.ui.page == "details":
            if key == "r":
                self.job.retry_file(self.ui.detail)
                self._say(i18n.t(self.lang, "msg.requeued_one", path=self.ui.detail[:50]))
            return
        if self.ui.page == "help":
            return

        # --- 3. dashboard-only keys -------------------------------------
        if key == "p":
            if snapshot["state"] == "paused":
                self.job.resume()
                self._say(i18n.t(self.lang, "msg.resumed"))
            elif snapshot["state"] == "running":
                self.job.pause()
                self._say(i18n.t(self.lang, "msg.paused"))
            else:
                self._say(i18n.t(self.lang, "msg.not_running"))
            return
        if key == "S":
            self.job.set_strategy("failover")
            self._say(i18n.t(self.lang, "msg.failover"))
            return
        if key == "r":
            count = self.job.retry_failed()
            self._say(i18n.t(self.lang, "msg.retried", count=count) if count
                      else i18n.t(self.lang, "msg.nothing_to_retry"))
            return
        if self.ui.message:
            self.ui.message = ""

    def _read_keys(self) -> list[str]:
        return self._reader.read_keys() if self._reader else []

    # -- loop -------------------------------------------------------------
    def _snapshot(self) -> dict:
        snapshot = self.job.snapshot()
        snapshot["repo"] = self.title
        return snapshot

    def _finished(self, snapshot: dict) -> bool:
        return snapshot["state"] in ("finished", "stopped")

    def run(self) -> None:
        if not self.caps.usable:
            # Not a real terminal: fall back to the plain text path.
            self.job.start(background=False)
            return
        with term.KeyReader() as reader:
            self._reader = reader
            self._enter()
            try:
                self.job.start(background=True)
                self._loop()
            finally:
                self._reader = None
                self._leave()

    def _sleep(self, seconds: float) -> None:
        """Sleep, but keep watching the keyboard so keys feel instant."""
        deadline = time.time() + seconds
        while time.time() < deadline and not self._quit:
            if self._read_keys_pending():
                return
            time.sleep(0.03)

    def _read_keys_pending(self) -> bool:
        probe = getattr(self._reader, "has_input", None)
        return bool(probe()) if probe else False

    def _loop(self) -> None:
        last_rate = 0.0
        while not self._quit:
            for key in self._read_keys():
                self._handle(key, self._snapshot())
                if self._quit:
                    break
            if self._quit:
                break

            width, height = term.size()
            if (width, height) != (self.caps.width, self.caps.height):
                self.caps.width, self.caps.height = width, height
                self._previous = []
                self._write(term.CLEAR)

            snapshot = self._snapshot()
            if time.time() - last_rate > 0.4:
                self._spark.append(snapshot["rate"])
                self._spark = self._spark[-120:]
                last_rate = time.time()
            self.ui.spark = self._spark

            # Expire transient messages so they do not stick forever.
            if self.ui.message and time.time() - self._message_at > MESSAGE_TTL:
                self.ui.message = ""

            finished = self._finished(snapshot)
            if finished:
                if not self._done_announced:
                    self._done_announced = True
                    self._finished_at = time.time()
                    self._say(i18n.t(self.lang, "msg.done"))
                elif self.exit_after and time.time() - self._finished_at > self.exit_after:
                    break
            else:
                self._done_announced = False

            self._draw(render.render(snapshot, self.caps, self.ui, self._data()))
            self._sleep(self.refresh)
