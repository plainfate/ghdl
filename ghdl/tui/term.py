"""Terminal layer: capabilities, raw mode, key reading, alternate screen.

No third-party dependencies and no ``curses`` (it is Unix-only), so the same
code drives Windows Terminal, macOS Terminal, Linux TTYs and SSH sessions.

Everything here degrades instead of crashing: if the terminal cannot do
something, :func:`detect` says so and the renderer switches to a simpler mode.
"""

from __future__ import annotations

import os
import shutil
import sys

IS_WINDOWS = sys.platform == "win32"

ENTER_ALT = "\x1b[?1049h"
LEAVE_ALT = "\x1b[?1049l"
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"
CLEAR = "\x1b[2J"
HOME = "\x1b[H"

ARROWS = {"A": "up", "B": "down", "C": "right", "D": "left",
          "H": "home", "F": "end"}
TILDES = {"1": "home", "2": "insert", "3": "delete", "4": "end",
          "5": "pgup", "6": "pgdn"}


class Capabilities:
    """What the current terminal can do."""

    def __init__(self, tty: bool, vt: bool, utf8: bool, color: bool,
                 width: int, height: int, stdin_tty: bool = True):
        self.tty = tty
        self.vt = vt
        self.utf8 = utf8
        self.color = color
        self.width = width
        self.height = height
        # Keyboard input needs a real console too, otherwise the UI would look
        # alive but ignore every key.
        self.stdin_tty = stdin_tty

    @property
    def usable(self) -> bool:
        return (self.tty and self.stdin_tty and self.vt
                and self.width >= 40 and self.height >= 10)

    def __repr__(self) -> str:
        return ("<caps tty=%s vt=%s utf8=%s color=%s %dx%d>"
                % (self.tty, self.vt, self.utf8, self.color, self.width, self.height))


def _enable_windows_vt() -> bool:
    """Turn on ANSI processing for the Windows console; False means "too old"."""
    if not IS_WINDOWS:
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)          # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        enable_vt = 0x0004
        if mode.value & enable_vt:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | enable_vt))
    except Exception:      # noqa: BLE001 - any failure means "no ANSI"
        return False


def size() -> tuple[int, int]:
    """Current terminal size; cheap enough to call every second."""
    dims = shutil.get_terminal_size((80, 24))
    return dims.columns, dims.lines


def detect(stream=None) -> Capabilities:
    stream = stream or sys.stdout
    is_tty = bool(getattr(stream, "isatty", lambda: False)())
    term = os.environ.get("TERM", "")
    vt = is_tty and term.lower() != "dumb"
    if vt and IS_WINDOWS:
        vt = _enable_windows_vt()
    encoding = (getattr(stream, "encoding", "") or "").lower()
    utf8 = "utf" in encoding or encoding in ("", "utf-8")
    color = vt and not os.environ.get("NO_COLOR")
    width, height = size()
    try:
        stdin_tty = bool(sys.stdin.isatty())
    except (AttributeError, ValueError, OSError):
        stdin_tty = False
    return Capabilities(is_tty, vt, utf8, color, width, height, stdin_tty)


# ------------------------------------------------------------------- keys
def parse_keys(data: bytes) -> list[str]:
    """Decode a raw byte chunk into key names (POSIX escape sequences)."""
    keys: list[str] = []
    index = 0
    while index < len(data):
        byte = data[index]
        if byte == 0x1B:                                  # ESC
            if index + 1 >= len(data):
                keys.append("esc")
                index += 1
                continue
            nxt = chr(data[index + 1])
            if nxt == "[":
                end = index + 2
                while end < len(data) and not (0x40 <= data[end] <= 0x7E):
                    end += 1
                if end >= len(data):
                    keys.append("esc")
                    index = len(data)
                    continue
                final = chr(data[end])
                body = data[index + 2:end].decode("ascii", "replace")
                if final in ARROWS:
                    keys.append(ARROWS[final])
                elif final == "~":
                    keys.append(TILDES.get(body, "unknown"))
                else:
                    keys.append("unknown")
                index = end + 1
                continue
            keys.append("esc")
            index += 1
            continue
        if byte in (0x0D, 0x0A):
            keys.append("enter")
        elif byte in (0x7F, 0x08):
            keys.append("backspace")
        elif byte == 0x09:
            keys.append("tab")
        elif byte == 0x03:
            keys.append("ctrlc")
        elif byte < 0x20:
            keys.append("unknown")
        else:
            # Decode one UTF-8 character (Chinese input, mostly pasted).
            for length in (1, 2, 3, 4):
                chunk = data[index:index + length]
                try:
                    keys.append(chunk.decode("utf-8"))
                    index += length
                    break
                except UnicodeDecodeError:
                    continue
            else:
                keys.append("unknown")
                index += 1
            continue
        index += 1
    return keys


class KeyReader:
    """Non-blocking key reader with raw/cbreak mode."""

    def __init__(self, stream=None):
        self.stream = stream or sys.stdin
        self._fd = None
        self._saved = None
        self._windows = IS_WINDOWS

    def __enter__(self) -> "KeyReader":
        if not self._windows:
            try:
                import termios
                import tty

                self._fd = self.stream.fileno()
                self._saved = termios.tcgetattr(self._fd)
                tty.setcbreak(self._fd)
            except Exception:      # noqa: BLE001 - keep going without raw mode
                self._fd = None
        return self

    def __exit__(self, *_exc) -> None:
        if self._saved is not None:
            try:
                import termios

                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)
            except Exception:      # noqa: BLE001
                pass
            self._saved = None

    def has_input(self) -> bool:
        """True when at least one key is waiting (never blocks)."""
        if self._windows:
            try:
                import msvcrt

                return bool(msvcrt.kbhit())
            except Exception:      # noqa: BLE001
                return False
        if self._fd is None:
            return False
        try:
            import select

            ready, _, _ = select.select([self._fd], [], [], 0)
            return bool(ready)
        except Exception:          # noqa: BLE001
            return False

    def read_keys(self) -> list[str]:
        """Return every key pressed since the last call (never blocks)."""
        if self._windows:
            return self._read_windows()
        return self._read_posix()

    def _read_windows(self) -> list[str]:
        import msvcrt

        keys: list[str] = []
        while msvcrt.kbhit():
            char = msvcrt.getwch()
            if char in ("\x00", "\xe0"):
                if not msvcrt.kbhit():
                    continue
                code = msvcrt.getwch()
                keys.append({"H": "up", "P": "down", "K": "left", "M": "right",
                             "I": "pgup", "Q": "pgdn", "G": "home", "O": "end"}
                            .get(code, "unknown"))
            elif char == "\r":
                keys.append("enter")
            elif char == "\x1b":
                keys.append("esc")
            elif char == "\x03":
                keys.append("ctrlc")
            elif char == "\x08":
                keys.append("backspace")
            else:
                keys.append(char)
        return keys

    def _read_posix(self) -> list[str]:
        import select

        if self._fd is None:
            return []
        ready, _, _ = select.select([self._fd], [], [], 0)
        if not ready:
            return []
        try:
            data = os.read(self._fd, 1024)
        except OSError:
            return []
        return parse_keys(data)
