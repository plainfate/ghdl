# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- TUI file list (`f`): virtual scrolling, `/` search, `F`/`D`/`A` filters,
  `o` sort, `enter` details, `r` retry a single file.
- TUI log view (`l`) with paging, `g`/`G`, and a 2000-line in-memory buffer.
- TUI mirror picker (`s` opens a list; arrows + enter) instead of blind cycling.
- TUI remembers the chosen language between runs (`state.json`).
- `ghdl attach` reports how many files it is hashing and counts sanitized names.
- Project scaffolding for release: Apache-2.0 `LICENSE`, `NOTICE`, `.gitignore`,
  `CONTRIBUTING.md`, GitHub Actions CI (3 OS × 4 Python versions + lint + build).
- TUI: `+` / `-` change the number of parallel transfers live, `0` resets to 8.
- TUI: re-layouts when the terminal is resized.
- TUI: `--tui-exit-after SECONDS` leaves the screen automatically after finishing.
- `ghdl get --retry-failed` retries only the files listed in `DEST/.ghdl/failed.txt`.
- `ghdl verify --json` for scripts and CI.
- Control file accepts `threads N`, `pause` and `resume` besides mirror commands.
- `ghdl attach --yes` skips the confirmation when replacing an existing `.git`.

### Changed
- **Chinese is now the default** for the CLI, `--help` and the TUI; English is
  opt-in via `--lang en` or `GHDL_LANG=en`. Flag names stay English.
- Mirror probing runs in parallel, streams a line per mirror and uses a 6 s quick
  pass (12 s patient retry only when nothing answered) — a 40-file run went from
  75 s to 23 s.
- `attach` now prints how many files it is about to hash instead of going silent.
- The tree cache expires after 24 hours instead of growing forever.
- `--log` rotates at 5 MiB.
- `--mirror`, `--mirror-strategy` and `--pin` are visible in `ghdl get --help`
  again (they had been hidden as "advanced", which made mirrors look unsupported).

### Fixed
- The TUI key bar truncated its last entry; it now drops the least important
  hints instead.
- The log view stayed empty unless `--log` was given.
- `--threads N` could never be raised at runtime: the pool spawned exactly N
  threads. It now spawns 64 and throttles the active count.
- `requeue_failed` was O(n²); it is a set lookup now.
- `--rotate-every` no longer rotates while the strategy is `failover`.
- `--retry-failed` ignored a UTF-8 BOM in the failed list.
- Help text on a 40-column terminal was truncated instead of wrapped.

## [1.2.0] — 2026-12-04

### Added
- `ghdl doctor` — one command that checks Python, git, config, disk, the GitHub
  API endpoints and every mirror, each with a "next:" hint.
- `ghdl attach` — give an already-downloaded tree its git metadata back
  (`--filter=blob:none` metadata clone + `read-tree` + `update-index --refresh`).
  The working tree is never rewritten and no file content is re-downloaded.
- `ghdl get` now confirms before starting and refuses to start when the target
  volume cannot hold the download (`--yes` skips the prompt).
- Default destination is `./<repo>` instead of the current directory.
- `ghdl --help-all` shows advanced flags; plain `--help` shows the common ones.
- `ghdl` with no arguments prints a three-step quick start.
- Per-mirror usage table at the end of a run.
- `--name-policy keep` for POSIX systems.
- `Job` control surface (`ghdl/job.py`): pause / resume / cancel / retry /
  switch-mirror plus a thread-safe `snapshot()`, ready for a TUI.
- Event hook (`Downloader(on_event=...)`) emitting `file_done`, `file_failed`
  and `done`.

### Fixed
- `name_policy` defaulted to `fullwidth` everywhere, rewriting perfectly legal
  POSIX file names. It is now platform-aware (`fullwidth` on Windows, `keep`
  elsewhere).
- `verify` ignored `--limit` and hashed with a single thread; it now honours
  `--limit` and runs a thread pool (`--threads`).
- Progress output wrote `\r` into pipes and CI logs. Non-TTY output is now one
  line every ten seconds.
- Resuming a finished tree reported a bogus multi-GB/s rate: skipped bytes no
  longer count as transferred.
- Tool files (`.ghdl-failed.txt`, `.ghdl-renamed.txt`, the control file) polluted
  the mirrored tree; they now live in `DEST/.ghdl/`.
- A blocked API endpoint cost a 60 s timeout before falling back; ref resolution
  is now raced across endpoints with an 8 s budget.
- Cancelling mid-transfer did not interrupt the socket; transfers now abort
  between chunks.
- The `attach` metadata clone moved `.git` across drives, which failed on git's
  read-only object files; the scratch clone now lives on the destination volume.
- Repositories containing Windows-illegal names could not be attached at all
  (`invalid path`); `core.protectNTFS=false` is now set for those trees.

### Changed
- `ghdl get` prints a human summary and the final location when it finishes.
- Errors carry a "next:" line with something actionable.

## [1.1.0] — 2026-12-03

### Added
- Mirror specs: built-in names, `NAME=URL` templates, bare templates.
- `--mirror-strategy failover|rotate|pin`, `--pin`, `--rotate-every`.
- Live mirror switching through `DEST/.ghdl/control`
  (`switch NAME`, `strategy NAME`).
- `ghdl.toml` configuration file, `ghdl init`, `--config` / `--no-config`.
- Mirror probing with a representative sample, Range detection, per-mirror
  health scoring and automatic disabling after repeated failures.
- Chunked downloads for Range-capable mirrors (`--chunk-size`).
- `verify --verify sha1` using git's blob object format.

## [1.0.0] — 2026-12-03

### Added
- `ghdl get|list|verify|mirrors`: parallel, resumable download of a GitHub
  repository tree through throttled mirrors.
- Adaptive concurrency (`--threads auto`), atomic `.part` → rename writes,
  size/sha1 resume checks, Windows-safe names, long-path support.
