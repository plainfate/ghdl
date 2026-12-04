"""Worker pool with adaptive concurrency and live progress.

The pool is deliberately boring: one queue, N threads, one monitor thread.
The only unusual part is :class:`Throttle`, which lets the controller change
how many transfers may run *at the same time* without killing threads.

Why bother: mirrors throttle per connection, so throughput grows roughly
linearly with concurrency — until the proxy decides you are abusive and it
collapses.  ``--threads auto`` hill-climbs around that cliff.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field

from . import fetch
from . import messages
from .paths import human_bytes, local_path, mkdirs_for, sanitize_path
from .verify import OK, check_file

STATE_DIR = ".ghdl"
FAILED_FILE = "failed.txt"
RENAMED_FILE = "renamed.txt"


def state_dir(root: str) -> str:
    """Tool-owned files live here so the mirrored tree stays pristine."""
    return os.path.join(root, STATE_DIR)


class Throttle:
    """A resizeable concurrency limit."""

    def __init__(self, target: int, lo: int = 1, hi: int = 128):
        self._cond = threading.Condition()
        self._target = max(lo, min(hi, int(target)))
        self._active = 0
        self._lo, self._hi = lo, hi

    def acquire(self, stop: threading.Event | None = None) -> bool:
        with self._cond:
            while self._active >= self._target:
                if stop is not None and stop.is_set():
                    return False
                self._cond.wait(0.5)
            self._active += 1
            return True

    def release(self) -> None:
        with self._cond:
            self._active -= 1
            self._cond.notify_all()

    def set_target(self, value: int) -> None:
        with self._cond:
            self._target = max(self._lo, min(self._hi, int(value)))
            self._cond.notify_all()

    @property
    def target(self) -> int:
        with self._cond:
            return self._target

    @property
    def active(self) -> int:
        with self._cond:
            return self._active


@dataclass
class Stats:
    files_total: int = 0
    files_done: int = 0
    files_skipped: int = 0
    files_failed: int = 0
    bytes_total: int = 0
    bytes_done: int = 0          # fetched during this run
    bytes_skipped: int = 0       # already present on disk
    started: float = field(default_factory=time.time)
    failures: list = field(default_factory=list)
    renamed: list = field(default_factory=list)

    @property
    def elapsed(self) -> float:
        return max(time.time() - self.started, 1e-6)

    @property
    def progress_bytes(self) -> int:
        """Fetched plus skipped: what the progress bar should show."""
        return self.bytes_done + self.bytes_skipped

    @property
    def rate(self) -> float:
        # Only real transfers count, otherwise resuming a finished tree shows
        # a bogus multi-GB/s spike.
        return self.bytes_done / self.elapsed

    def summary(self, lang: str = "zh") -> str:
        return messages.t(lang, "summary",
                          done=self.files_done + self.files_skipped, total=self.files_total,
                          skipped=self.files_skipped, failed=self.files_failed,
                          bytes=human_bytes(self.progress_bytes),
                          total_bytes=human_bytes(self.bytes_total),
                          elapsed=_duration(self.elapsed), rate=self.rate / 1024**2)


def _duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return "%dh%02dm" % (hours, minutes)
    if minutes:
        return "%dm%02ds" % (minutes, secs)
    return "%ds" % secs


class Downloader:
    def __init__(self, files, root: str, mirrors, api=None, owner: str = "", repo: str = "",
                 threads: int | str = 16, verify: str = "size", retries: int = 6,
                 timeout: float = 60.0, order: str = "size-asc", name_policy: str = "fullwidth",
                 chunk_size: int = 0, chunk_threads: int = 4, quiet: bool = False,
                 log_path: str | None = None, limit: int | None = None,
                 control_path: str | None = None, rotate_every: int = 0,
                 on_event=None, lang: str = "zh"):
        self.files = list(files)
        self.root = os.path.abspath(root)
        self.mirrors = mirrors
        self.api = api
        self.owner, self.repo = owner, repo
        self.auto = threads == "auto"
        # Spawn a fixed pool of threads and let the throttle decide how many run;
        # that is what makes `--threads N` adjustable at runtime.
        self.worker_count = 64
        initial = 8 if self.auto else max(1, min(int(threads), self.worker_count))
        self.verify = verify
        self.retries = retries
        self.timeout = timeout
        self.order = order
        self.name_policy = name_policy
        self.chunk_size = chunk_size
        self.chunk_threads = chunk_threads
        self.quiet = quiet
        self.log_path = log_path
        self.limit = limit
        self.control_path = control_path
        self.rotate_every = rotate_every
        self._since_rotate = 0
        self._current_mirror = None
        self.on_event = on_event
        self.lang = lang if lang in messages.LANGS else "zh"
        self.interactive = (not quiet) and sys.stdout.isatty()

        self.stop = threading.Event()
        self.paused = threading.Event()
        self.files_state: dict[str, dict] = {}
        self.state_version = 0
        self.log_lines: deque = deque(maxlen=2000)
        self.throttle = Throttle(initial, 1, self.worker_count)
        self.stats = Stats()
        self._queue: deque = deque()
        self._lock = threading.Lock()
        self._windows: deque = deque(maxlen=12)   # (timestamp, bytes_done)
        self._best_rate = 0.0

    # -- setup ------------------------------------------------------------
    def _prepare(self) -> None:
        entries = self.files
        if self.order == "size-desc":
            entries = sorted(entries, key=lambda e: -e.size)
        elif self.order == "path":
            entries = sorted(entries, key=lambda e: e.path)
        else:
            entries = sorted(entries, key=lambda e: e.size)

        self.stats.files_total = len(entries)
        self.stats.bytes_total = sum(e.size for e in entries)
        for entry in entries:
            self._queue.append(entry)
            self.files_state[entry.path] = {
                "status": "pending", "size": entry.size, "attempts": 0,
                "error": "", "mirror": "", "started": 0.0, "finished": 0.0,
            }
        if self.limit:
            for _ in range(max(0, len(self._queue) - self.limit)):
                self._queue.pop()

    def _mark(self, path: str, **fields) -> None:
        with self._lock:
            state = self.files_state.get(path)
            if state is not None:
                state.update(fields)
            self.state_version += 1

    def _local_rel(self, path: str) -> str:
        rel = sanitize_path(path, self.name_policy)
        if rel != path:
            with self._lock:
                self.stats.renamed.append((path, rel))
        return rel

    # -- one file ---------------------------------------------------------
    def _write_blob(self, dest: str, payload: bytes) -> None:
        mkdirs_for(dest)
        tmp = dest + ".part"
        with open(tmp, "wb") as handle:
            handle.write(payload)
        os.replace(tmp, dest)

    def _one(self, entry) -> None:
        rel = self._local_rel(entry.path)
        dest = local_path(self.root, rel)

        state = check_file(dest, entry.size, entry.sha, self.verify)
        if state == OK:
            self._mark(entry.path, status="skipped", finished=time.time())
            with self._lock:
                self.stats.files_skipped += 1
                self.stats.bytes_skipped += entry.size
            return

        last = "unknown"
        tried: set[str] = set()
        # With several mirrors available, give each one a short leash: a stalled
        # mirror must not hold a worker for a minute when another can serve the file.
        alternatives = len([m for m in self.mirrors.healthy if m.supports(entry.size)])
        retries = self.retries if alternatives <= 1 else max(1, min(2, self.retries))
        timeout = self.timeout if alternatives <= 1 else min(self.timeout, 20.0)
        while True:
            if self.stop.is_set():
                return
            mirror = self.mirrors.pick(entry.size, exclude=tried)
            if mirror is None:
                if not tried:
                    if self.mirrors.strategy == "pin":
                        last = "pinned mirror %r is unavailable" % self.mirrors.pinned
                    else:
                        last = "no healthy mirror can serve this file"
                break
            tried.add(mirror.name)
            self._current_mirror = mirror
            with self._lock:
                attempts = self.files_state.get(entry.path, {}).get("attempts", 0) + 1
            self._mark(entry.path, status="running", mirror=mirror.name,
                       attempts=attempts, started=time.time(), error="")
            try:
                fetch.download(mirror.url(entry.path), dest, entry.size,
                               retries=retries, timeout=timeout,
                               chunk_size=self.chunk_size, chunk_threads=self.chunk_threads,
                               stop=self.stop)
                self._credit(mirror, entry.size)
                with self._lock:
                    self.stats.files_done += 1
                    self.stats.bytes_done += entry.size
                self._mark(entry.path, status="done", finished=time.time())
                self._emit("file_done", path=entry.path, size=entry.size, mirror=mirror.name)
                return
            except fetch.FetchError as exc:
                last = "%s: %s" % (exc.kind, exc)
                self.mirrors.penalize(mirror)
                if exc.kind == fetch.BLOCKED and self.api is not None:
                    try:
                        self._write_blob(dest, self.api.blob(self.owner, self.repo, entry.sha))
                        self._credit(mirror, entry.size)
                        with self._lock:
                            self.stats.files_done += 1
                            self.stats.bytes_done += entry.size
                        self._mark(entry.path, status="done", finished=time.time())
                        self._emit("file_done", path=entry.path, size=entry.size,
                                   mirror=mirror.name)
                        return
                    except Exception as api_exc:   # noqa: BLE001
                        last += " | blob api: %r" % (api_exc,)
            except Exception as exc:            # noqa: BLE001 - never kill a worker
                last = repr(exc)[:120]
                self.mirrors.penalize(mirror)

        with self._lock:
            self.stats.files_failed += 1
            self.stats.failures.append((entry.path, last))
        self._mark(entry.path, status="failed", error=last, finished=time.time())
        self._emit("file_failed", path=entry.path, error=last)

    def _credit(self, mirror, size: int) -> None:
        """Account a finished file to its mirror and rotate when asked to."""
        mirror.served_files += 1
        mirror.served_bytes += size
        if self.rotate_every and self.mirrors.strategy == "rotate":
            with self._lock:
                self._since_rotate += size
                due = self._since_rotate >= self.rotate_every
                if due:
                    self._since_rotate = 0
            if due:
                self.mirrors.advance()

    # -- workers ----------------------------------------------------------
    def _worker(self) -> None:
        while not self.stop.is_set():
            if self.paused.is_set():
                time.sleep(0.2)
                continue
            if not self.throttle.acquire(self.stop):
                return
            try:
                with self._lock:
                    if not self._queue:
                        return
                    entry = self._queue.popleft()
            finally:
                self.throttle.release()
            try:
                self._one(entry)
            except Exception as exc:            # noqa: BLE001
                with self._lock:
                    self.stats.files_failed += 1
                    self.stats.failures.append((entry.path, repr(exc)[:120]))

    # -- control (used by Job / TUI) --------------------------------------
    def set_workers(self, value: int) -> int:
        """Change how many transfers may run at once (live)."""
        target = max(1, min(int(value), self.worker_count))
        self.throttle.set_target(target)
        self._emit("workers", target=target)
        return target

    def set_paused(self, value: bool) -> None:
        """Stop handing out new files; transfers already running finish."""
        if value:
            self.paused.set()
        else:
            self.paused.clear()

    def requeue_failed(self) -> int:
        """Put failed files back at the front of the queue; return how many."""
        with self._lock:
            failed = {path for path, _ in self.stats.failures}
            retry = [entry for entry in self.files if entry.path in failed]
            self.stats.failures.clear()
            self.stats.files_failed = 0
            for entry in reversed(retry):
                self._queue.appendleft(entry)
                state = self.files_state.get(entry.path)
                if state is not None:
                    state.update(status="pending", error="", attempts=0)
            self.state_version += 1
        return len(retry)

    def requeue_path(self, path: str) -> bool:
        """Retry one file by path (used by the file list)."""
        entry = next((e for e in self.files if e.path == path), None)
        if entry is None:
            return False
        with self._lock:
            self.stats.failures = [item for item in self.stats.failures if item[0] != path]
            self._queue.appendleft(entry)
            if self.files_state.get(path, {}).get("status") == "failed":
                self.stats.files_failed = max(0, self.stats.files_failed - 1)
        self._mark(path, status="pending", error="", attempts=0)
        return True

    @property
    def queue_size(self) -> int:
        with self._lock:
            return len(self._queue)

    def current_rate(self) -> float:
        return self._window_rate()

    # -- monitor ----------------------------------------------------------
    def _log(self, message: str) -> None:
        self.log_lines.append("%s %s" % (time.strftime("%H:%M:%S"), message))
        if not self.log_path:
            return
        try:
            if os.path.getsize(self.log_path) > 5 * 1024 * 1024:
                os.replace(self.log_path, self.log_path + ".1")
        except OSError:
            pass
        try:
            with open(self.log_path, "a", encoding="utf-8") as handle:
                handle.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
        except OSError:
            pass

    def _emit(self, kind: str, **fields) -> None:
        """Publish an event; a broken UI must never kill the download."""
        callback = self.on_event
        if callback is None:
            return
        try:
            callback(kind, fields)
        except Exception:      # noqa: BLE001
            pass

    def _progress_line(self) -> str:
        line = self._render_progress()
        self._last_line = line
        return line

    def _render_progress(self) -> str:
        done = self.stats.progress_bytes
        total = max(self.stats.bytes_total, 1)
        percent = 100.0 * done / total
        rate = self._window_rate()
        eta = (total - done) / rate if rate > 1 else 0
        mirror = getattr(self._current_mirror, "name", "-")
        return ("[%5.1f%%] %s/%s  %6.2f MB/s  %s %-6s  %d/%d %s  %s %d  %s %d  %s %d  %s:%s"
                % (percent, human_bytes(done), human_bytes(total), rate / 1024**2,
                   messages.t(self.lang, "eta"), _duration(eta),
                   self.stats.files_done + self.stats.files_skipped, self.stats.files_total,
                   messages.t(self.lang, "files"), messages.t(self.lang, "workers"),
                   self.throttle.target, messages.t(self.lang, "queue"), len(self._queue),
                   messages.t(self.lang, "fail"), self.stats.files_failed,
                   self.mirrors.strategy, mirror))

    def _window_rate(self) -> float:
        if len(self._windows) < 2:
            return 0.0
        (t0, b0), (t1, b1) = self._windows[0], self._windows[-1]
        return (b1 - b0) / max(t1 - t0, 1e-6)

    def _adapt(self) -> None:
        """Hill-climb the concurrency limit around the measured throughput."""
        rate = self._window_rate()
        if rate <= 0:
            return
        target = self.throttle.target
        if rate > self._best_rate * 1.05:
            self._best_rate = rate
            self.throttle.set_target(min(self.worker_count, int(target * 1.3) + 1))
        elif rate < self._best_rate * 0.80:
            self._best_rate = rate * 1.1
            self.throttle.set_target(max(2, int(target * 0.7)))

    def _control(self, command: str, parts: list) -> str | None:
        """Handle the non-mirror commands of the control file."""
        if command == "threads" and len(parts) > 1:
            try:
                value = self.set_workers(int(parts[1]))
            except ValueError:
                return "threads: not a number: %r" % parts[1]
            return "threads set to %d" % value
        if command == "pause":
            self.set_paused(True)
            return "paused"
        if command == "resume":
            self.set_paused(False)
            return "resumed"
        return None

    def _monitor(self) -> None:
        last_log = 0.0
        while not self.stop.is_set():
            time.sleep(2)
            with self._lock:
                snapshot = (self.stats.bytes_done, self.stats.files_done,
                            self.stats.files_skipped, self.stats.files_failed)
            self._windows.append((time.time(), snapshot[0]))
            if self.auto:
                self._adapt()
            control = self.mirrors.apply_control(self.control_path, extra=self._control)
            if control:
                self._log("control: " + control)
                if not self.quiet:
                    print("\rcontrol: " + control + "   ", flush=True)
            line = self._progress_line()
            now = time.time()
            if not self.quiet:
                if self.interactive:
                    print("\r" + line + "   ", end="", flush=True)
                elif now - last_log > 10 and line != getattr(self, "_printed_line", ""):
                    print(line, flush=True)      # no carriage returns into a pipe
                    self._printed_line = line
            if now - last_log > 10:
                self._log(line)
                last_log = now
            if snapshot[1] + snapshot[2] >= self.stats.files_total or (
                    not self._queue and self.throttle.active == 0):
                break

    # -- entry point ------------------------------------------------------
    def run(self) -> Stats:
        if not getattr(self, "_prepared", False):
            self._prepare()
            self._prepared = True
        self.stop.clear()
        self.paused.clear()
        os.makedirs(self.root, exist_ok=True)
        os.makedirs(state_dir(self.root), exist_ok=True)
        self._log("start: %d files, %s, threads=%s, verify=%s, order=%s"
                  % (self.stats.files_total, human_bytes(self.stats.bytes_total),
                     "auto" if self.auto else self.worker_count, self.verify, self.order))
        monitor = threading.Thread(target=self._monitor, name="monitor", daemon=True)
        monitor.start()
        workers = [threading.Thread(target=self._worker, name="dl-%d" % i, daemon=True)
                   for i in range(self.worker_count)]
        for worker in workers:
            worker.start()
        try:
            for worker in workers:
                worker.join()
        except KeyboardInterrupt:
            self.stop.set()
            print("\ninterrupted — partial files kept, rerun to resume", flush=True)
        finally:
            self.stop.set()
            monitor.join(timeout=3)
            if not self.quiet:
                line = self._progress_line()
                if line != getattr(self, "_printed_line", ""):
                    print(("\r" if self.interactive else "") + line, end="")
                    print("   " if self.interactive else "", flush=True)
                    self._printed_line = line

        self._emit("done", files_done=self.stats.files_done,
                   files_failed=self.stats.files_failed, bytes=self.stats.bytes_done,
                   seconds=self.stats.elapsed)
        self._write_reports()
        usage = self.mirrors.summary()
        if usage and not self.quiet:
            print("\n" + usage)
        self._log("done: " + self.stats.summary())
        return self.stats

    def _write_reports(self) -> None:
        if self.stats.failures or self.stats.renamed:
            os.makedirs(state_dir(self.root), exist_ok=True)
        if self.stats.failures:
            path = os.path.join(state_dir(self.root), FAILED_FILE)
            with open(path, "w", encoding="utf-8") as handle:
                for name, error in self.stats.failures:
                    handle.write("%s\t%s\n" % (name, error))
        if self.stats.renamed:
            path = os.path.join(state_dir(self.root), RENAMED_FILE)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("# original\tstored-as\n")
                for original, stored in self.stats.renamed:
                    handle.write("%s\t%s\n" % (original, stored))
