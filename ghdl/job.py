"""Job: the state machine and control surface around a Downloader.

The CLI drives a :class:`~ghdl.pool.Downloader` directly.  Anything with a UI
(a TUI now, anything else later) drives a ``Job`` instead: it adds pause /
cancel / retry / mirror switching and a thread-safe :meth:`snapshot` that a
renderer can poll without touching downloader internals.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from . import pool

IDLE = "idle"
RUNNING = "running"
PAUSED = "paused"
CANCELLING = "cancelling"
STOPPED = "stopped"
FINISHED = "finished"


class Job:
    def __init__(self, downloader: pool.Downloader, history: int = 200,
                 probe_sample: tuple[str, int] | None = None):
        self.downloader = downloader
        self.probe_sample = probe_sample
        self.state = IDLE
        self.history: deque = deque(maxlen=history)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        downloader.on_event = self._on_event

    # -- events -----------------------------------------------------------
    def _on_event(self, kind: str, fields: dict) -> None:
        with self._lock:
            self.history.append((time.time(), kind, dict(fields)))
            if kind == "done":
                self.state = FINISHED

    # -- lifecycle --------------------------------------------------------
    def start(self, background: bool = True) -> "Job":
        if self.state not in (IDLE, FINISHED, STOPPED):
            raise RuntimeError("job already running (state=%s)" % self.state)
        with self._lock:
            self.state = RUNNING
        if background:
            self._thread = threading.Thread(target=self._run, name="job", daemon=True)
            self._thread.start()
        else:
            self._run()
        return self

    def _run(self) -> None:
        try:
            self.downloader.run()
        finally:
            with self._lock:
                if self.state != STOPPED:
                    self.state = STOPPED if self.downloader.stop.is_set() else FINISHED

    def wait(self, timeout: float | None = None) -> bool:
        if self._thread is None:
            return True
        self._thread.join(timeout)
        return not self._thread.is_alive()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # -- controls ---------------------------------------------------------
    def pause(self) -> bool:
        with self._lock:
            if self.state != RUNNING:
                return False
            self.state = PAUSED
        self.downloader.set_paused(True)
        return True

    def resume(self) -> bool:
        with self._lock:
            if self.state != PAUSED:
                return False
            self.state = RUNNING
        self.downloader.set_paused(False)
        return True

    def cancel(self) -> bool:
        with self._lock:
            if self.state not in (RUNNING, PAUSED):
                return False
            self.state = CANCELLING
        self.downloader.stop.set()
        return True

    def retry_failed(self) -> int:
        """Requeue failures and, if the job already ended, start it again."""
        count = self.downloader.requeue_failed()
        if count and not self.running:
            with self._lock:
                self.state = RUNNING
            self._thread = threading.Thread(target=self._run, name="job", daemon=True)
            self._thread.start()
        return count

    def set_workers(self, value: int) -> int:
        return self.downloader.set_workers(value)

    def files_page(self, offset: int = 0, limit: int = 20, status: str = "",
                   search: str = "", sort: str = "path") -> tuple[int, list]:
        """One page of the file list plus the total number of matches."""
        state = self.downloader.files_state
        version = self.downloader.state_version
        with self._lock:
            cache = getattr(self, "_order_cache", None)
            key = (sort, len(state), version if sort == "status" else 0)
            if cache is None or cache[0] != key:
                rows = list(state.items())
                if sort == "size":
                    rows.sort(key=lambda item: -item[1]["size"])
                elif sort == "status":
                    rows.sort(key=lambda item: (item[1]["status"], item[0]))
                else:
                    rows.sort(key=lambda item: item[0])
                self._order_cache = (key, [path for path, _ in rows])
            paths = self._order_cache[1]

        matches = []
        needle = search.lower()
        for path in paths:
            info = state.get(path)
            if info is None:
                continue
            if status and info["status"] != status:
                continue
            if needle and needle not in path.lower():
                continue
            row = {"path": path}
            row.update(info)
            matches.append(row)
        return len(matches), matches[offset:offset + limit]

    def files_count(self, status: str = "", search: str = "") -> int:
        state = self.downloader.files_state
        needle = search.lower()
        count = 0
        for path, info in state.items():
            if status and info["status"] != status:
                continue
            if needle and needle not in path.lower():
                continue
            count += 1
        return count

    def file_detail(self, path: str) -> dict:
        info = dict(self.downloader.files_state.get(path) or {})
        info.setdefault("path", path)
        return info

    def log_lines(self, limit: int = 2000) -> list[str]:
        return list(self.downloader.log_lines)[-limit:]

    def retry_file(self, path: str) -> bool:
        return self.downloader.requeue_path(path)

    def add_mirror(self, name: str, template: str):
        """Add a mirror and probe it with the same sample the CLI used."""
        path, size = self.probe_sample if self.probe_sample else (None, 0)
        return self.downloader.mirrors.add(name, template, path, size)

    def switch_mirror(self, name: str) -> None:
        self.downloader.mirrors.pin(name)

    def set_strategy(self, strategy: str) -> None:
        self.downloader.mirrors.set_strategy(strategy)

    # -- snapshot ---------------------------------------------------------
    def snapshot(self) -> dict:
        downloader = self.downloader
        stats = downloader.stats
        with self._lock:
            state = self.state
            events = list(self.history)[-20:]
        rate = downloader.current_rate()
        remaining = max(stats.bytes_total - stats.progress_bytes, 0)
        current = getattr(downloader, "_current_mirror", None)
        return {
            "state": state,
            "strategy": downloader.mirrors.strategy,
            "pinned": downloader.mirrors.pinned,
            "files_total": stats.files_total,
            "files_done": stats.files_done,
            "files_skipped": stats.files_skipped,
            "files_failed": stats.files_failed,
            "bytes_total": stats.bytes_total,
            "bytes_done": stats.bytes_done,
            "bytes_skipped": stats.bytes_skipped,
            "rate": rate,
            "eta": remaining / rate if rate > 1 else 0.0,
            "workers": downloader.throttle.target,
            "queue": downloader.queue_size,
            "elapsed": stats.elapsed,
            "mirrors": [
                {"name": mirror.name, "ok": mirror.ok, "rate": mirror.rate,
                 "range": mirror.range_ok, "errors": mirror.errors,
                 "served_files": mirror.served_files, "served_bytes": mirror.served_bytes,
                 "current": mirror is current}
                for mirror in downloader.mirrors.mirrors
            ],
            "events": [{"t": stamp, "kind": kind, "fields": fields}
                       for stamp, kind, fields in events],
        }
