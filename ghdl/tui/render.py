"""Pure rendering: a snapshot plus terminal capabilities in, lines out.

Nothing in this module touches the terminal, the clock or the filesystem, so
every layout, truncation and fallback rule can be unit tested without a TTY.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from ..paths import display_width, human_bytes
from . import i18n

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
RED = "\x1b[31m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
BLUE = "\x1b[34m"
CYAN = "\x1b[36m"

SPARK = "▁▂▃▄▅▆▇█"
SPARK_ASCII = "._-~=+*#"


@dataclass
class Ui:
    """Everything the renderer needs to know about the interface state."""

    page: str = "dashboard"
    lang: str = "en"
    message: str = ""
    confirm: str = ""
    spark: list = field(default_factory=list)
    # file list
    files_offset: int = 0
    files_status: str = ""          # "", "failed", "pending"
    files_search: str = ""
    files_sort: str = "path"
    files_selected: int = 0
    # search prompt
    input_mode: str = ""            # "", "search"
    search_buffer: str = ""
    # overlays
    detail: str = ""                # path shown in the details page
    picker: bool = False
    picker_index: int = 0
    # log
    log_offset: int = 0


# ------------------------------------------------------------------ helpers
def _fit(text: str, width: int) -> str:
    """Pad or truncate ``text`` to exactly ``width`` display columns."""
    if width <= 0:
        return ""
    visible = 0
    out = []
    for char in text:
        step = display_width(char)
        if visible + step > width:
            break
        out.append(char)
        visible += step
    if visible < width:
        out.append(" " * (width - visible))
    return "".join(out)


def _wrap(text: str, width: int, indent: str = " ") -> list[str]:
    """Greedy word wrap by display width (CJK has no spaces, so it also breaks)."""
    if width <= 2:
        return [_clip(text, width)]
    lines, current = [], ""
    for word in text.split(" "):
        candidate = (current + " " + word).strip() if current else word
        if display_width(candidate) <= width - len(indent):
            current = candidate
            continue
        if current:
            lines.append(current)
        while display_width(word) > width - len(indent):
            cut, used = "", 0
            for char in word:
                step = display_width(char)
                if used + step > width - len(indent):
                    break
                cut += char
                used += step
            lines.append(cut)
            word = word[len(cut):]
        current = word
    if current:
        lines.append(current)
    return [indent + line for line in lines]


def _ellipsis(caps) -> str:
    return "…" if caps.utf8 else "..."


def _clip(text: str, width: int, ellipsis: str = "…") -> str:
    """Truncate with an ellipsis, never wider than ``width``."""
    if display_width(text) <= width:
        return text
    if width <= 1:
        return text[:width]
    body = []
    used = 0
    for char in text:
        step = display_width(char)
        if used + step > width - 1:
            break
        body.append(char)
        used += step
    return "".join(body) + ellipsis


def _paint(text: str, code: str, caps) -> str:
    if not caps.color or not code:
        return text
    return code + text + RESET


def _bar(fraction: float, width: int, caps) -> str:
    fraction = min(max(fraction, 0.0), 1.0)
    filled = int(round(fraction * width))
    full, empty = ("█", "░") if caps.utf8 else ("#", "-")
    return full * filled + empty * (width - filled)


def _sparkline(values: list, caps, width: int) -> str:
    chars = SPARK if caps.utf8 else SPARK_ASCII
    if not values:
        return " " * width
    values = values[-width:]
    peak = max(values) or 1
    out = "".join(chars[min(len(chars) - 1, int(value / peak * (len(chars) - 1)))]
                  for value in values)
    return out.rjust(width)


def _duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return "%dh%02dm" % (hours, minutes)
    if minutes:
        return "%dm%02ds" % (minutes, secs)
    return "%ds" % secs


def _rate(bytes_per_second: float) -> str:
    return "%.2f MB/s" % (bytes_per_second / 1024**2)


def _rule(width: int, caps) -> str:
    return ("─" if caps.utf8 else "-") * width


def _state_color(state: str) -> str:
    return {"running": GREEN, "paused": YELLOW, "cancelling": RED,
            "stopped": RED, "finished": GREEN}.get(state, CYAN)


# ------------------------------------------------------------------ sections
def _header(snapshot: dict, caps, ui: Ui) -> str:
    state = i18n.t(ui.lang, "state." + snapshot["state"])
    left = "%s  %s" % (i18n.t(ui.lang, "title"), snapshot.get("repo") or "")
    lang_label = "中文" if ui.lang == "zh" else "EN"
    right = "%s  %s" % (state.upper(), lang_label)
    if caps.width < 60:
        right = state.upper()
    gap = max(1, caps.width - display_width(left) - display_width(right))
    line = _clip(left, caps.width, _ellipsis(caps)) + " " * gap + _clip(right, caps.width, _ellipsis(caps))
    return _paint(_fit(line, caps.width), _state_color(snapshot["state"]), caps)


def _progress(snapshot: dict, caps, ui: Ui) -> str:
    total = max(snapshot["bytes_total"], 1)
    done = snapshot["bytes_done"] + snapshot["bytes_skipped"]
    fraction = done / total
    percent = "%5.1f%%" % (100 * fraction)
    size = "%s / %s" % (human_bytes(done), human_bytes(total))
    if caps.width < 60:
        bar_width = max(10, caps.width - len(percent) - 2)
        return _fit(percent + " " + _bar(fraction, bar_width, caps), caps.width)
    bar_width = max(10, caps.width - len(percent) - display_width(size) - 4)
    return _fit("%s %s  %s" % (_bar(fraction, bar_width, caps), percent, size), caps.width)


def _stats(snapshot: dict, caps, ui: Ui) -> str:
    parts = [
        _rate(snapshot["rate"]),
        "%s %s" % (i18n.t(ui.lang, "eta"), _duration(snapshot["eta"])),
        "%d/%d %s" % (snapshot["files_done"] + snapshot["files_skipped"],
                      snapshot["files_total"], i18n.t(ui.lang, "files")),
    ]
    if caps.width >= 60:
        parts.append("%s %d" % (i18n.t(ui.lang, "failed"), snapshot["files_failed"]))
        parts.append("%s %d" % (i18n.t(ui.lang, "workers"), snapshot["workers"]))
        parts.append("%s %d" % (i18n.t(ui.lang, "queue"), snapshot["queue"]))
    text = "   ".join(parts)
    if caps.width >= 80:
        text += "   " + _sparkline(ui.spark, caps, 24)
    return _fit(_clip(text, caps.width, _ellipsis(caps)), caps.width)


def _mirror_rows(snapshot: dict, caps, ui: Ui, limit: int) -> list[str]:
    rows = []
    mirrors = snapshot["mirrors"]
    if not mirrors:
        return rows
    if caps.width < 60:
        mirrors = [m for m in mirrors if m["current"]] or mirrors[:1]
    for mirror in mirrors[:limit]:
        marker = "▶" if mirror["current"] else " "
        if not caps.utf8:
            marker = ">" if mirror["current"] else " "
        name = mirror["name"][:16]
        if mirror["ok"]:
            rate = "%6.1f KB/s" % (mirror["rate"] / 1024)
            flags = "R" if mirror["range"] else "-"
        else:
            rate = "   dead   "
            flags = "-"
        served = human_bytes(mirror["served_bytes"]) if mirror["served_files"] else "-"
        errors = (" !%d" % mirror["errors"]) if mirror["errors"] else ""
        if caps.width < 60:
            line = "%s %-14s %s%s" % (marker, name, rate, errors)
        else:
            line = "%s %-16s %s  %s  %8s%s" % (marker, name, rate, flags, served, errors)
        if mirror["current"]:
            line = _paint(line, BOLD, caps)
        rows.append(_fit(line, caps.width))
    return rows


def _event_line(event: dict, caps, ui: Ui) -> str:
    stamp = time.strftime("%H:%M:%S", time.localtime(event["t"]))
    kind = event["kind"]
    fields = event["fields"]
    if kind == "file_done":
        text = "%s  %s  %s  %s" % ("✓" if caps.utf8 else "ok",
                                   fields.get("path", ""), human_bytes(fields.get("size", 0)),
                                   fields.get("mirror", ""))
        color = GREEN
    elif kind == "file_failed":
        text = "%s  %s  %s" % ("✗" if caps.utf8 else "!!",
                               fields.get("path", ""), fields.get("error", ""))
        color = RED
    elif kind == "done":
        text = "%s  %d files, %s" % ("done", fields.get("files_done", 0),
                                     human_bytes(fields.get("bytes", 0)))
        color = GREEN
    else:
        text = "%s  %s" % (kind, fields)
        color = DIM
    return _paint(_fit(_clip("%s  %s" % (stamp, text), caps.width, _ellipsis(caps)), caps.width), color, caps)


def _keys(caps, ui: Ui) -> str:
    """Key bar that drops the least important hints instead of truncating."""
    def label(name):
        return i18n.t(ui.lang, "key." + name)

    essential = ["switch", "pause", "cancel", "quit"]
    extras = ["files", "log", "workers", "retry", "lang", "help"]
    if caps.width >= 100:
        extras.insert(0, "auto")
    parts = [label(name) for name in essential]
    for name in extras:
        candidate = parts + [label(name)]
        if display_width("  ".join(candidate)) <= caps.width:
            parts = candidate
        else:
            break
    return _fit("  ".join(parts), caps.width)


# ------------------------------------------------------------------ pages
def render_dashboard(snapshot: dict, caps, ui: Ui) -> list[str]:
    width, height = caps.width, caps.height
    lines = [_header(snapshot, caps, ui),
             _progress(snapshot, caps, ui),
             _stats(snapshot, caps, ui),
             _rule(width, caps)]

    mirror_budget = 1 if height < 18 else min(len(snapshot["mirrors"]), 6)
    lines.extend(_mirror_rows(snapshot, caps, ui, mirror_budget))
    lines.append(_rule(width, caps))

    footer = [_rule(width, caps), _keys(caps, ui)]
    if ui.message:
        footer.insert(0, _paint(_fit(_clip(ui.message, width), width), YELLOW, caps))

    label = " " + i18n.t(ui.lang, "events")
    lines.append(_fit(_paint(label, DIM, caps), width))

    used = len(lines) + len(footer)
    room = max(1, height - used)
    events = snapshot.get("events", [])[-room:]
    for event in events:
        lines.append(_event_line(event, caps, ui))
    while len(lines) < height - len(footer):
        lines.append(" " * width)
    lines.extend(footer)
    return lines[:height]


STATUS_ICON = {"done": ("✓", "ok"), "running": ("▶", ">>"),
               "failed": ("✗", "!!"), "skipped": ("⏭", "--"),
               "pending": ("·", "..")}
STATUS_COLOR = {"done": GREEN, "running": CYAN, "failed": RED, "skipped": DIM}


def _status_icon(status: str, caps) -> str:
    wide, narrow = STATUS_ICON.get(status, ("?", "??"))
    return wide if caps.utf8 else narrow


def _file_row(row: dict, caps, ui: Ui, selected: bool) -> str:
    icon = _status_icon(row.get("status", "pending"), caps)
    size = human_bytes(row.get("size", 0))
    path = row["path"]
    if caps.width >= 100 and row.get("mirror"):
        tail = "%-14s" % row["mirror"]
    elif row.get("status") == "failed" and row.get("error"):
        tail = _clip(row["error"], 24, _ellipsis(caps))
    else:
        tail = ""
    room = caps.width - display_width(icon) - 2 - 10 - (display_width(tail) + 2 if tail else 0)
    line = "%s %s %10s %s" % (icon, _clip(path, max(10, room), _ellipsis(caps)), size, tail)
    if selected:
        line = _paint(line, BOLD, caps)
    return _paint(_fit(line, caps.width), STATUS_COLOR.get(row.get("status", ""), ""), caps)


def render_files(snapshot: dict, caps, ui: Ui, data: dict) -> list[str]:
    width, height = caps.width, caps.height
    total = data.get("total", 0)
    rows = data.get("files", [])
    shown_from = ui.files_offset + 1 if rows else 0
    shown_to = ui.files_offset + len(rows)
    label = " %s  %d/%d  [%d-%d]  %s  %s  %s" % (
        "files", total, snapshot["files_total"], shown_from, shown_to,
        "filter=" + (ui.files_status or "all"),
        "sort=" + ui.files_sort,
        ("search=" + ui.files_search) if ui.files_search else "")
    head = [_fit(_paint(_clip(label, width, _ellipsis(caps)), BOLD, caps), width)]

    body_height = max(1, height - 3)
    body = []
    for index, row in enumerate(rows[:body_height]):
        selected = (ui.files_offset + index) == ui.files_selected
        body.append(_file_row(row, caps, ui, selected))
    while len(body) < body_height:
        body.append(" " * width)

    footer = [_rule(width, caps), _files_keys(caps, ui)]
    return head + body + footer


def _files_keys(caps, ui: Ui) -> str:
    if ui.input_mode == "search":
        prompt = " /" + ui.search_buffer
        return _fit(_paint(_clip(prompt, caps.width, "..."), YELLOW, caps), caps.width)
    parts = ["↑↓ move", "/ search", "F failed", "D pending", "A all",
             "o sort", "r retry", "enter details", "esc back"]
    return _fit(_clip("  ".join(parts), caps.width, _ellipsis(caps)), caps.width)


def render_log(caps, ui: Ui, data: dict) -> list[str]:
    width, height = caps.width, caps.height
    lines = data.get("log", [])
    body_height = max(1, height - 3)
    start = max(0, min(ui.log_offset, max(0, len(lines) - body_height)))
    window = lines[start:start + body_height]
    span = "[%d-%d of %d]" % (start + 1, start + len(window), len(lines)) if lines else "[empty]"
    head = [_fit(_paint(" log  " + span, BOLD, caps), width)]
    body = [_fit(line, width) for line in window]
    while len(body) < body_height:
        body.append(" " * width)
    footer = [_rule(width, caps),
              _fit("  ".join(["↑↓ scroll", "pgup/pgdn", "g/G top/end", "esc back"]), width)]
    return head + body + footer


def render_picker(snapshot: dict, caps, ui: Ui) -> list[str]:
    width, height = caps.width, caps.height
    mirrors = snapshot["mirrors"]
    head = [_fit(_paint(" choose a mirror   (strategy: %s)" % snapshot["strategy"], BOLD, caps),
                 width), ""]
    body = []
    for index, mirror in enumerate(mirrors):
        marker = "▶" if index == ui.picker_index else " "
        if not caps.utf8:
            marker = ">" if index == ui.picker_index else " "
        state = ("%6.1f KB/s" % (mirror["rate"] / 1024)) if mirror["ok"] else "   dead   "
        line = "%s %-18s %s  %s" % (marker, mirror["name"], state,
                                    "range" if mirror["range"] else "")
        if mirror["current"]:
            line += "   (in use)"
        body.append(_fit(line, width))
    while len(head) + len(body) < height - 2:
        body.append(" " * width)
    if ui.input_mode == "mirror":
        prompt = " new mirror  name=url_template  " + ui.search_buffer
        footer = [_rule(width, caps), _fit(_paint(_clip(prompt, width, "..."), YELLOW, caps), width)]
    else:
        footer = [_rule(width, caps),
                  _fit("  ↑↓ choose    enter use    a add mirror    esc cancel", width)]
    return head + body + footer


def render_details(caps, ui: Ui, data: dict) -> list[str]:
    width, height = caps.width, caps.height
    row = data.get("detail") or {}
    lines = [_fit(_paint(" file details", BOLD, caps), width), ""]
    for key, value in (("path", row.get("path", "")),
                       ("status", row.get("status", "")),
                       ("size", human_bytes(row.get("size", 0))),
                       ("mirror", row.get("mirror") or "-"),
                       ("attempts", str(row.get("attempts", 0))),
                       ("error", row.get("error") or "-")):
        for chunk in _wrap("%-9s %s" % (key, value), width):
            lines.append(_fit(chunk, width))
    while len(lines) < height - 2:
        lines.append(" " * width)
    lines.append(_rule(width, caps))
    lines.append(_fit("  r retry this file    esc back", width))
    return lines


def render_help(caps, ui: Ui) -> list[str]:
    width, height = caps.width, caps.height
    title = " %s — %s" % (i18n.t(ui.lang, "title"), i18n.t(ui.lang, "help"))
    lines = [_fit(_paint(title, BOLD, caps), width), ""]
    for row in i18n.t(ui.lang, "help.body"):
        for chunk in _wrap(row, width):
            lines.append(_fit(chunk, width))
    lines.append("")
    lines.append(_fit(" " + i18n.t(ui.lang, "msg.done"), width))
    lines.append(_rule(width, caps))
    lines.append(_keys(caps, ui))
    while len(lines) < height:
        lines.append(" " * width)
    return lines[:height]


def render(snapshot: dict, caps, ui: Ui, data: dict | None = None) -> list[str]:
    data = data or {}
    if ui.page == "help":
        return render_help(caps, ui)
    if ui.page == "files":
        return render_files(snapshot, caps, ui, data)
    if ui.page == "log":
        return render_log(caps, ui, data)
    if ui.page == "details":
        return render_details(caps, ui, data)
    if ui.page == "picker":
        return render_picker(snapshot, caps, ui)
    return render_dashboard(snapshot, caps, ui)


def diff(previous: list[str], current: list[str]) -> list[tuple[int, str]]:
    """Rows that changed between two frames (1-based row index, text)."""
    changes = []
    for index, line in enumerate(current):
        if index >= len(previous) or previous[index] != line:
            changes.append((index + 1, line))
    return changes
