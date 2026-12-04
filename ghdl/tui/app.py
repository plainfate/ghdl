"""The interactive loop: read keys, poll the job, redraw what changed."""

from __future__ import annotations

import json
import os
import sys
import time

from . import i18n, render, term
from .. import config as config_mod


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

    # -- keys -------------------------------------------------------------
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
            else:
                name, _, template = text.partition("=")
                if not template:
                    name, template = "", text
                try:
                    mirror = self.job.add_mirror(name.strip(), template.strip())
                    self.ui.message = "added %s" % mirror.name
                    self.ui.picker_index = len(self.job.snapshot()["mirrors"]) - 1
                except Exception as exc:      # noqa: BLE001 - show it, do not crash
                    self.ui.message = "add failed: %s" % str(exc)[:80]
            self.ui.input_mode = ""
            self.ui.search_buffer = ""
            return
        if len(key) == 1 and key.isprintable():
            self.ui.search_buffer += key

    def _move(self, delta: int, total: int) -> None:
        size = self._page_size()
        self.ui.files_offset = max(0, min(self.ui.files_offset + delta,
                                          max(0, total - size)))
        self.ui.files_selected = max(0, min(self.ui.files_selected + delta,
                                            max(0, total - 1)))

    def _handle_files(self, key: str, snapshot: dict) -> None:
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
        elif key == "D":
            self.ui.files_status = "" if self.ui.files_status == "pending" else "pending"
            self.ui.files_offset = 0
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
            if rows:
                path = rows[0]["path"]
                if key == "enter":
                    self.ui.detail = path
                    self.ui.page = "details"
                else:
                    self.job.retry_file(path)
                    self.ui.message = "requeued %s" % path[:60]

    def _handle(self, key: str, snapshot: dict) -> None:
        if self.ui.input_mode:
            self._handle_input(key)
            return
        message = self.ui.message
        if key == "q":
            if self.ui.confirm == "quit" or not self.job.running:
                self._quit = True
                return
            self.ui.confirm = "quit"
            self.ui.message = i18n.t(self.lang, "msg.confirm_quit")
            return
        if key == "x":
            if self.ui.confirm == "cancel":
                self.job.cancel()
                self.ui.message = ""
                self.ui.confirm = ""
            else:
                self.ui.confirm = "cancel"
                self.ui.message = i18n.t(self.lang, "msg.confirm_cancel")
            return
        self.ui.confirm = ""

        if key == "f":
            self.ui.page = "files"
            return
        if key == "l":
            self.ui.page = "log"
            return
        if key == "d":
            self.ui.page = "dashboard"
            return
        if self.ui.page == "picker":
            if key in ("up", "k"):
                self.ui.picker_index = max(0, self.ui.picker_index - 1)
            elif key in ("down", "j"):
                self.ui.picker_index = min(len(snapshot["mirrors"]) - 1,
                                           self.ui.picker_index + 1)
            elif key == "enter":
                mirror = snapshot["mirrors"][self.ui.picker_index]
                self.job.switch_mirror(mirror["name"])
                self.ui.message = i18n.t(self.lang, "msg.pinned", name=mirror["name"])
                self.ui.page = "dashboard"
            elif key == "a":
                self.ui.input_mode = "mirror"
                self.ui.search_buffer = ""
            elif key == "esc":
                self.ui.page = "dashboard"
            return
        if self.ui.page == "files":
            self._handle_files(key, snapshot)
            if key == "esc":
                self.ui.page = "dashboard"
            return
        if self.ui.page == "log":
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
            elif key == "esc":
                self.ui.page = "dashboard"
            return
        if self.ui.page == "details":
            if key == "r":
                self.job.retry_file(self.ui.detail)
                self.ui.message = "requeued %s" % self.ui.detail[:60]
            elif key == "esc":
                self.ui.page = "files"
            return

        if key == "s":
            self.ui.picker_index = 0
            self.ui.page = "picker"
            return
        elif key == "S":
            self.job.set_strategy("failover")
            self.ui.message = i18n.t(self.lang, "msg.failover")
        elif key == "p":
            if snapshot["state"] == "paused":
                self.job.resume()
                self.ui.message = i18n.t(self.lang, "msg.resumed")
            else:
                self.job.pause()
                self.ui.message = i18n.t(self.lang, "msg.paused")
        elif key == "r":
            count = self.job.retry_failed()
            self.ui.message = (i18n.t(self.lang, "msg.retried", count=count) if count
                               else i18n.t(self.lang, "msg.nothing_to_retry"))
        elif key in ("+", "=", "-", "0"):
            current = snapshot["workers"]
            if key in ("+", "="):
                target = self.job.set_workers(current + 8)
            elif key == "-":
                target = self.job.set_workers(current - 8)
            else:
                target = self.job.set_workers(8)
            self.ui.message = "%s: %d" % (i18n.t(self.lang, "workers"), target)
        elif key == "t":
            self.lang = "zh" if self.lang == "en" else "en"
            self.ui.lang = self.lang
            self.ui.message = ""
            save_lang(self.lang)
        elif key in ("?", "h"):
            self.ui.page = "dashboard" if self.ui.page == "help" else "help"
        elif key in ("esc", "ctrlc"):
            if self.ui.page == "help":
                self.ui.page = "dashboard"
            else:
                self.job.cancel()
                self._quit = True
        elif message:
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

    def _loop(self) -> None:
        last = 0.0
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
            if time.time() - last > 0.4:
                self._spark.append(snapshot["rate"])
                self._spark = self._spark[-120:]
                last = time.time()
            self.ui.spark = self._spark
            self._draw(render.render(snapshot, self.caps, self.ui, self._data()))
            if self._finished(snapshot):
                self.ui.message = i18n.t(self.lang, "msg.done")
                self._draw(render.render(snapshot, self.caps, self.ui, self._data()))
                self._wait_for_exit()
                return
            time.sleep(self.refresh)

    def _wait_for_exit(self) -> None:
        deadline = time.time() + self.exit_after if self.exit_after else None
        while not self._quit:
            if deadline is not None and time.time() > deadline:
                return
            for key in self._read_keys():
                if key in ("q", "enter", "esc", "ctrlc"):
                    self._quit = True
                elif key in ("?", "h"):
                    self.ui.page = "dashboard" if self.ui.page == "help" else "help"
                    self._draw(render.render(self._snapshot(), self.caps, self.ui))
            time.sleep(0.1)
