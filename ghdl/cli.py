"""Command line interface: ``ghdl get | list | verify | mirrors | doctor | init``."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from ._version import __version__
from . import api as api_mod
from . import arghelp
from . import messages
from . import config as config_mod
from . import gitmeta
from . import mirrors as mirrors_mod
from . import pool
from .paths import display_width, human_bytes, local_path
from .verify import MISSING, OK, SHA, SIZE, check_file

REPO_RE = re.compile(r"([^/]+)/([^/@]+?)(?:\.git)?(?:@([^/]+))?$")

# Chinese is the default: this project is written for Chinese users.
_LANG = os.environ.get("GHDL_LANG", "zh")


def m(key: str, **kwargs) -> str:
    return messages.t(_LANG, key, **kwargs)


def force_utf8_streams() -> None:
    """Make stdout/stderr survive a non-UTF-8 console (cp1252, GBK…).

    Windows redirects console output with the locale encoding, so printing
    Chinese help text to a file raised UnicodeEncodeError and killed the
    process.  Reconfiguring to UTF-8 with replacement is the portable fix.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def _prescan_lang(argv: list[str]) -> str | None:
    """Read --lang before argparse builds its help strings."""
    for index, item in enumerate(argv):
        if item == "--lang" and index + 1 < len(argv):
            return argv[index + 1]
        if item.startswith("--lang="):
            return item.split("=", 1)[1]
    return None

CARD = m("card", version=__version__)


# ---------------------------------------------------------------- helpers
def parse_repo(text: str) -> tuple[str, str, str | None]:
    """Accept ``owner/repo``, ``owner/repo@ref`` and full GitHub URLs."""
    cleaned = text.strip()
    for prefix in ("https://", "http://"):
        while prefix in cleaned:
            cleaned = cleaned.split(prefix, 1)[1]
    cleaned = cleaned.rstrip("/")
    if cleaned.startswith("github.com/"):
        cleaned = cleaned[len("github.com/"):]
    match = REPO_RE.search(cleaned)
    if not match:
        raise SystemExit("cannot parse repository %r (expected owner/repo)" % (text,))
    owner, repo, ref = match.group(1), match.group(2), match.group(3)
    return owner, repo, ref


def match_paths(entries, include: str | None, exclude: str | None):
    def matches(path: str, patterns: list[str]) -> bool:
        base = path.rsplit("/", 1)[-1]
        for pattern in patterns:
            if "/" in pattern:
                if fnmatch.fnmatch(path, pattern):
                    return True
            elif fnmatch.fnmatch(base, pattern):
                return True
        return False

    inc = [p for p in (include or "").split(",") if p]
    exc = [p for p in (exclude or "").split(",") if p]
    out = []
    for entry in entries:
        if inc and not matches(entry.path, inc):
            continue
        if exc and matches(entry.path, exc):
            continue
        out.append(entry)
    return out


def build_api(args, quiet: bool = False):
    """Resolve the ref and fetch the tree, failing over across API bases."""
    if not quiet:
        print(m("fetching"), flush=True)
    bases = [args.api_mirror] if args.api_mirror else None
    token = args.token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    cache_dir = None if getattr(args, "no_cache", False) else getattr(args, "cache_dir", None)
    return api_mod.connect_tree(args.owner, args.repo, args.ref, bases=bases, token=token,
                                timeout=args.timeout, cache_dir=cache_dir)


def default_ref(api, owner: str, repo: str, ref: str) -> str:
    """Turn ``HEAD`` into a concrete branch name so raw URLs work everywhere."""
    if ref != "HEAD":
        return ref
    try:
        return api._json("/repos/%s/%s" % (owner, repo))["default_branch"]
    except Exception:            # noqa: BLE001 - fall back to master
        return "master"


def make_mirror_set(args, ref: str) -> mirrors_mod.MirrorSet:
    return mirrors_mod.MirrorSet(
        args.owner, args.repo, ref,
        specs=args.mirror or None,
        timeout=args.timeout,
        strategy=args.mirror_strategy or "failover",
        pin=args.pin or None)


def describe_policy(args) -> str:
    strategy = "pin" if args.pin else (args.mirror_strategy or "failover")
    pinned = (" pinned=%s" % args.pin) if args.pin else ""
    count = len(args.mirror) if args.mirror else len(mirrors_mod.DEFAULT_TEMPLATES)
    return m("policy", strategy=strategy, pinned=pinned, count=count)


def free_space(path: str) -> int | None:
    """Free bytes on the volume that will hold ``path`` (walks up to a parent)."""
    probe = os.path.abspath(path)
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        return shutil.disk_usage(probe).free
    except OSError:
        return None


def confirm_plan(dest: str, files: int, total: int, yes: bool) -> bool | None:
    """Show what is about to happen; None means "not enough space"."""
    free = free_space(dest)
    def label(text: str) -> str:
        pad = max(0, 10 - display_width(text))
        return "  " + text + " " * pad

    print()
    print(label(m("plan.dest")) + os.path.abspath(dest))
    print(label(m("plan.files")) + str(files))
    print(label(m("plan.size")) + human_bytes(total))
    if free is not None:
        print(label(m("plan.free")) + human_bytes(free))
    if free is not None and free < total:
        print("\n  " + m("plan.nospace", need=human_bytes(total), free=human_bytes(free)))
        print("  " + m("plan.nospace_hint"))
        return None
    if yes or not sys.stdin.isatty():
        return True
    try:
        answer = input("\n  " + m("plan.start")).strip().lower()
    except (EOFError, OSError):
        return True          # no usable stdin: behave like --yes
    return answer in ("", "y", "yes")


# ---------------------------------------------------------------- commands
def cmd_list(args) -> int:
    api, sha, entries = build_api(args)
    entries = match_paths(entries, arghelp.join_globs(args.include),
                          arghelp.join_globs(args.exclude))
    if args.limit:
        entries = entries[: args.limit]
    if args.json:
        print(json.dumps([{"path": e.path, "size": e.size, "sha": e.sha} for e in entries],
                         ensure_ascii=False, indent=2))
    else:
        for entry in entries:
            print("%12d  %s" % (entry.size, entry.path))
        print("\n%d files, %s" % (len(entries), human_bytes(sum(e.size for e in entries))))
    return 0


def cmd_mirrors(args) -> int:
    if not args.repo:
        rows = [{"name": name, "template": template,
                 "max_size": mirrors_mod.MAX_SIZE.get(name)}
                for name, template in mirrors_mod.DEFAULT_TEMPLATES]
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            print(m("mirrors.builtin"))
            for row in rows:
                limit = row["max_size"]
                print("%-16s %s%s" % (row["name"], row["template"],
                                      ("  (max %s)" % human_bytes(limit)) if limit else ""))
            print("\n" + m("mirrors.hint2"))
        return 0

    api, sha, entries = build_api(args)
    sample = mirrors_mod.pick_sample(entries)
    if sample is None:
        print(m("nothing"), file=sys.stderr)
        return 2
    if not args.json:
        print(m("probe.with", path=sample.path, size=human_bytes(sample.size)) + "\n")
    mirror_set = make_mirror_set(args, args.ref)
    mirror_set.probe(sample.path, sample.size, attempts=1,
                     timeout=min(args.timeout, 10.0))
    if args.json:
        print(json.dumps([{"name": m.name, "ok": m.ok, "rate": round(m.rate, 1),
                           "range": m.range_ok, "note": m.note}
                          for m in mirror_set.mirrors], indent=2))
    else:
        print(mirror_set.describe())
        print("\n" + describe_policy(args))
    return 0


def cmd_get(args) -> int:
    dest = args.dest or args.repo
    api, sha, entries = build_api(args, quiet=args.quiet)
    ref = default_ref(api, args.owner, args.repo, args.ref)
    entries = match_paths(entries, arghelp.join_globs(args.include),
                          arghelp.join_globs(args.exclude))
    if args.min_size:
        entries = [e for e in entries if e.size >= args.min_size]
    if args.max_size:
        entries = [e for e in entries if e.size <= args.max_size]
    if not entries:
        print(m("nothing"), file=sys.stderr)
        return 2
    if args.limit:
        entries = entries[: args.limit]

    if args.retry_failed:
        report = os.path.join(dest, pool.STATE_DIR, pool.FAILED_FILE)
        if not os.path.exists(report):
            print(m("retry.nolist", path=report), file=sys.stderr)
            return 2
        with open(report, encoding="utf-8-sig") as handle:   # tolerate a BOM
            wanted = {line.split("\t", 1)[0].strip() for line in handle if line.strip()}
        entries = [e for e in entries if e.path in wanted]
        if not entries:
            print(m("retry.empty"))
            return 0
        print(m("retrying", count=len(entries)), flush=True)

    total = sum(e.size for e in entries)
    print(m("get.header", repo=args.repo, ref=ref, files=len(entries),
            size=human_bytes(total), policy=describe_policy(args)), flush=True)
    if args.dry_run:
        for entry in entries:
            print("%12d  %s" % (entry.size, entry.path))
        return 0

    decision = confirm_plan(dest, len(entries), total, args.yes)
    if decision is None:
        return 4
    if not decision:
        print(m("plan.cancelled"))
        return 0

    mirror_set = make_mirror_set(args, ref)
    sample = mirrors_mod.pick_sample(entries)
    if args.no_probe:
        for mirror in mirror_set.mirrors:
            mirror.ok = True
            mirror.note = "unprobed"
    else:
        print(m("probing", count=len(mirror_set.mirrors)), flush=True)

        def report(mirror):
            state = ("%6.1f KB/s" % (mirror.rate / 1024)) if mirror.ok else (mirror.note or "unavailable")
            print("  %-16s %s" % (mirror.name, state), flush=True)

        # Fast pass first: a mirror that cannot answer in a few seconds is not
        # worth blocking the download for.  Only a total wipeout triggers a
        # patient second pass.
        mirror_set.probe(sample.path, sample.size, attempts=1,
                         timeout=min(args.timeout, 6.0), on_result=report)
        if not mirror_set.healthy:
            print(m("probe.retry"), flush=True)
            mirror_set.probe(sample.path, sample.size, attempts=2,
                             timeout=min(args.timeout, 12.0), on_result=report)
    if args.pin:
        pinned = mirror_set.by_name(args.pin)
        if pinned is None or not pinned.ok:
            print(m("mirrors.pin_dead", name=args.pin,
                    note=pinned.note if pinned else "unknown"), file=sys.stderr)
            return 3
    if not mirror_set.healthy:
        print(m("mirrors.none") + "\n" + mirror_set.describe(), file=sys.stderr)
        print(m("mirrors.none_hint"), file=sys.stderr)
        return 3
    if not args.quiet:
        if args.chunk_size and not mirror_set.supports_range():
            print("note: no mirror honours Range — chunked mode disabled", flush=True)
            args.chunk_size = 0

    control_path = args.control_file
    if control_path is None:
        control_path = os.path.join(dest, pool.STATE_DIR, mirrors_mod.CONTROL_FILE)
    elif control_path.lower() in ("none", "off", ""):
        control_path = None

    downloader = pool.Downloader(
        entries, dest, mirror_set, api=api, owner=args.owner, repo=args.repo,
        threads=args.threads, verify=args.verify, retries=args.retries, timeout=args.timeout,
        order=args.order, name_policy=args.name_policy, chunk_size=args.chunk_size,
        chunk_threads=args.chunk_threads, quiet=args.quiet, log_path=args.log,
        control_path=control_path, rotate_every=args.rotate_every,
        lang=args.lang or _LANG)
    print(m("start"), flush=True)
    stats = downloader.run()

    print("\n" + stats.summary(_LANG))
    print("%s: %s" % (m("done.location"), os.path.abspath(dest)))
    if stats.failures:
        report = os.path.join(dest, pool.STATE_DIR, pool.FAILED_FILE)
        print(m("done.failed", count=len(stats.failures), path=report))
        print(m("done.retry_hint"))
        return 1
    return 0


def cmd_verify(args) -> int:
    api, sha, entries = build_api(args)
    entries = match_paths(entries, arghelp.join_globs(args.include),
                          arghelp.join_globs(args.exclude))

    # A partial download (--include/--max-size/--limit) must not turn into
    # "thousands of files missing": check what was actually requested.
    selected_path = os.path.join(args.dest, pool.STATE_DIR, pool.SELECTED_FILE)
    if not args.all and os.path.exists(selected_path):
        try:
            with open(selected_path, encoding="utf-8") as handle:
                wanted = {line.strip() for line in handle if line.strip()}
        except OSError:
            wanted = set()
        if wanted:
            entries = [e for e in entries if e.path in wanted]
            print(m("verify.subset", count=len(entries)), flush=True)

    if args.limit:
        entries = entries[: args.limit]
    if not entries:
        print(m("nothing"), file=sys.stderr)
        return 2

    def check(entry):
        path = local_path(args.dest, entry.path)
        mode = args.check or getattr(args, "_settings", {}).get("verify") or "size"
        return entry, check_file(path, entry.size, entry.sha, mode)

    workers = args.threads
    if workers in (None, "auto"):
        workers = min(32, (os.cpu_count() or 4) * 2)
    workers = max(1, int(workers))

    started = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool_:
        results = list(pool_.map(check, entries))

    problems = [(state, entry) for entry, state in results if state != OK]
    if args.json:
        print(json.dumps({
            "checked": len(results),
            "ok": len(results) - len(problems),
            "problems": [{"state": state, "path": entry.path, "size": entry.size}
                         for state, entry in problems],
        }, ensure_ascii=False, indent=2))
        return 0 if not problems else 1
    total_bytes = sum(entry.size for entry, state in results if state == OK)
    print(m("verify.summary", checked=len(results), ok=len(results) - len(problems),
            bytes=human_bytes(total_bytes), bad=len(problems), secs=time.time() - started))
    for state, entry in problems[:20]:
        label = {MISSING: "missing", SIZE: "size-mismatch", SHA: "sha-mismatch"}.get(state, state)
        print("  %-13s %s (%s)" % (label, entry.path[:100], human_bytes(entry.size)))
    if len(problems) > 20:
        print("  … and %d more" % (len(problems) - 20))
    if problems:
        print(m("verify.hint"))
    return 0 if not problems else 1


def cmd_doctor(args) -> int:
    """一条命令回答"为什么用不了"。"""
    problems = 0

    def line(mark: str, text: str, hint: str = "") -> None:
        nonlocal problems
        label = {"OK": m("doctor.ok"), "WARN": m("doctor.warn"), "FAIL": m("doctor.fail")}[mark]
        if mark == "FAIL":
            problems += 1
        print("%-4s %s" % (label, text))
        if hint:
            print("     " + m("doctor.next", hint=hint))

    version_ok = sys.version_info >= (3, 10)
    line("OK" if version_ok else "FAIL",
         m("doctor.python", value=sys.version.split()[0]),
         "" if version_ok else m("doctor.hint_python"))

    git = shutil.which("git")
    line("OK" if git else "WARN",
         m("doctor.git", value=git or m("doctor.notfound")),
         "" if git else m("doctor.hint_git"))

    found = config_mod.discover()
    line("OK" if found else "WARN",
         m("doctor.config", value=str(found) if found else m("doctor.config_none")),
         "" if found else m("doctor.hint_config"))

    free = free_space(os.getcwd())
    if free is not None:
        mark = "OK" if free > 5 * 1024**3 else "WARN"
        line(mark, m("doctor.disk", free=human_bytes(free), where=os.getcwd()),
             "" if mark == "OK" else m("doctor.hint_disk"))

    if getattr(args, "owner", None):
        print("\n" + m("doctor.api"))
        for base in api_mod.API_BASES:
            started = time.time()
            try:
                client = api_mod.GitHubApi(base, token=args.token, timeout=8.0, retries=1)
                client.commit(args.owner, args.repo, args.ref)
                line("OK", "%s (%.1fs)" % (base, time.time() - started))
            except Exception as exc:      # noqa: BLE001
                text = str(exc)
                if "rate limit" in text.lower():
                    line("WARN", "%s (%s)" % (base, text[:60]), m("doctor.hint_rate"))
                else:
                    line("FAIL", "%s (%s)" % (base, text[:60]), m("doctor.hint_api"))

        print("\n" + m("doctor.mirrors"))
        try:
            api, sha, entries = api_mod.connect_tree(
                args.owner, args.repo, args.ref, token=args.token, timeout=args.timeout)
            sample = mirrors_mod.pick_sample(entries)
            mirror_set = make_mirror_set(args, args.ref)
            if sample:
                mirror_set.probe(sample.path, sample.size, attempts=1,
                                 timeout=min(args.timeout, 10.0))
            for mirror in mirror_set.mirrors:
                if mirror.ok:
                    line("OK", "%-16s %8.1f KB/s  range=%s"
                         % (mirror.name, mirror.rate / 1024, mirror.range_ok))
                else:
                    line("WARN", "%-16s %s" % (mirror.name, mirror.note or m("doctor.notfound")),
                         m("doctor.hint_mirror"))
        except Exception as exc:          # noqa: BLE001
            line("FAIL", m("doctor.tree_fail", err=str(exc)[:80]), m("doctor.hint_tree"))
    else:
        print("\n" + m("doctor.skip"))
        print("     " + m("doctor.tip"))

    print("\n" + m("doctor.problems", count=problems))
    return 0 if problems == 0 else 1


def cmd_attach(args) -> int:
    """Give an already-downloaded tree its git metadata back."""
    dest = args.dest or args.repo
    if args.force and not args.yes and sys.stdin.isatty():
        print(m("attach.confirm", path=os.path.abspath(dest)))
        try:
            if input("  continue? [y/N] ").strip().lower() not in ("y", "yes"):
                print("cancelled")
                return 0
        except (EOFError, OSError):
            pass
    remote = args.remote or "https://github.com/%s/%s.git" % (args.owner, args.repo)
    if not args.quiet:
        print(m("attach.start", remote=remote), flush=True)
    counts = gitmeta.attach(dest, remote, ref=args.ref, force=args.force)
    print(gitmeta.describe(counts))
    return 0


def cmd_init(args) -> int:
    target = args.path
    if os.path.exists(target) and not args.force:
        print("%s already exists (use --force to overwrite)" % target, file=sys.stderr)
        return 1
    written = config_mod.write_template(target)
    print("wrote %s" % written)
    print("next: edit it, then run `ghdl get owner/repo -o DIR`")
    return 0


# ---------------------------------------------------------------- argparse
def build_parser(advanced: bool = False) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ghdl",
        description="Parallel, resumable downloader for GitHub repository trees "
                    "(built for throttled mirrors).",
        epilog="Exit codes: 0 ok · 1 some files failed · 2 bad arguments/config · "
               "3 no usable mirror · 4 not enough disk space · 130 interrupted. "
               "Config: ./ghdl.toml or %s" % config_mod.user_config_path())

    def opt(target, *flags, adv=False, **kwargs):
        if adv and not advanced:
            kwargs["help"] = argparse.SUPPRESS
        if "help" in kwargs and isinstance(kwargs["help"], str):
            kwargs["help"] = m(kwargs["help"]) if kwargs["help"].startswith("help.") else kwargs["help"]
        target.add_argument(*flags, **kwargs)

    opt(parser, "--version", action="version", version="ghdl " + __version__)
    opt(parser, "--lang", choices=messages.LANGS, default=None, help="help.lang")
    opt(parser, "--help-all", action="store_true",
        help="show every option, including advanced ones")

    def common(sub):
        opt(sub, "repo", help="help.repo")
        opt(sub, "--ref", default="HEAD", help="help.ref")
        opt(sub, "--include", action="append", default=None, metavar="GLOB",
            help="help.include")
        opt(sub, "--exclude", action="append", default=None, metavar="GLOB",
            help="help.exclude")
        opt(sub, "--limit", type=int, default=0, help="help.limit")
        opt(sub, "--timeout", type=float, default=None, help="help.timeout")
        opt(sub, "--token", "-T", default=None,
            help="GitHub token (or GITHUB_TOKEN)")
        opt(sub, "--api-mirror", default=None,
            help="help.api_mirror")
        opt(sub, "--cache-dir", default=os.path.join(tempfile.gettempdir(), "ghdl-cache"),
            adv=True, help="where to cache tree listings (default: %(default)s)")
        opt(sub, "--no-cache", action="store_true", adv=True,
            help="ignore and skip the tree cache")
        opt(sub, "--version", action="version", version="ghdl " + __version__)
        opt(sub, "--config", default=None, adv=True, help="config file to read (default: auto)")
        opt(sub, "--no-config", action="store_true", adv=True,
            help="ignore any config file")

    def mirror_options(sub):
        opt(sub, "--mirror", "--mirrors", dest="mirror", action="append", default=None,
            metavar="NAME=URL",
            help="help.mirror")
        opt(sub, "--mirror-strategy", default=None, choices=mirrors_mod.STRATEGIES,
            help="help.strategy")
        opt(sub, "--pin", default=None, metavar="NAME",
            help="help.pin")

    subs = parser.add_subparsers(dest="command")
    parser._ghdl_subs = []

    get = subs.add_parser(
        "get",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="download a tree")
    common(get)
    mirror_options(get)
    opt(get, "-o", "-d", "--dest", default=None, metavar="DIR",
        help="help.dest")
    opt(get, "--threads", "-j", default=None, help="help.threads")
    opt(get, "--verify", choices=("none", "size", "sha1"), default=None,
        help="help.verify")
    opt(get, "--yes", "-y", action="store_true", help="help.yes")
    opt(get, "--retry-failed", action="store_true",
        help="help.retry_failed")
    opt(get, "--no-probe", action="store_true",
        help="help.no_probe")
    opt(get, "--dry-run", "-n", action="store_true", help="help.dry_run")
    opt(get, "--quiet", "-q", action="store_true", help="help.quiet")
    opt(get, "--lang", choices=("en", "zh"), default=None,
        help="help.lang")
    opt(get, "--log", "-l", default=None, metavar="FILE", help="help.log")
    opt(get, "--min-size", type=arghelp.parse_size, default=0, metavar="SIZE",
        help="help.min_size")
    opt(get, "--max-size", type=arghelp.parse_size, default=0, metavar="SIZE",
        help="help.max_size")
    opt(get, "--order", choices=("size-asc", "size-desc", "path"), default=None, adv=True,
        help="download order (default: smallest first)")
    opt(get, "--name-policy", choices=("keep", "fullwidth", "skip", "raise"), default=None,
        adv=True, help="how to handle names the OS cannot store (default: platform)")
    opt(get, "--retries", type=int, default=None, adv=True)
    opt(get, "--chunk-size", type=arghelp.parse_size, default=None, adv=True,
        help="bytes per chunk for Range-capable mirrors (0 = one stream per file)")
    opt(get, "--chunk-threads", type=int, default=None, adv=True)
    opt(get, "--rotate-every", type=arghelp.parse_size, default=None, metavar="SIZE",
        adv=True,
        help="switch to the next mirror after this many bytes")
    opt(get, "--control-file", default=None, metavar="PATH", adv=True,
        help="file watched for live 'switch NAME' / 'strategy NAME' commands "
             "(default: DEST/%s/%s)" % (pool.STATE_DIR, mirrors_mod.CONTROL_FILE))
    get.epilog = (
        "examples:\n"
        "  ghdl get owner/repo                     # into ./repo\n"
        "  ghdl get owner/repo -o D:\\data -y      # pick the directory, no prompt\n"
        "  ghdl get owner/repo --include '*.pdf'    # only PDFs\n"
        "  ghdl get owner/repo --max-size 50M       # skip large files\n"
        "  ghdl get owner/repo -j 32 -q             # 32 workers, quiet\n"
        "  ghdl get owner/repo --retry-failed       # only what failed last time\n")
    get.set_defaults(func=cmd_get)

    listing = subs.add_parser("list", help="list the tree without downloading")
    common(listing)
    opt(listing, "--json", action="store_true")
    listing.set_defaults(func=cmd_list)

    verify = subs.add_parser(
        "verify",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="compare a local directory with the remote tree")
    common(verify)
    opt(verify, "-d", "--dest", default=".", metavar="DIR", help="directory to check")
    opt(verify, "--check", "--mode", dest="check", choices=("size", "sha1"), default=None,
        help="how to compare: size (fast) or sha1 (reads everything)")
    opt(verify, "--verify", dest="check", choices=("size", "sha1"),
        help=argparse.SUPPRESS)          # kept for scripts written before 1.3
    opt(verify, "--threads", "-j", default=None,
        help="parallel hashing threads (default: 8)")
    opt(verify, "--json", action="store_true", help="help.json")
    opt(verify, "--all", action="store_true",
        help="check the whole repository, not just what the last download selected")
    verify.epilog = (
        "examples:\n"
        "  ghdl verify owner/repo -d repo            # compare sizes (seconds)\n"
        "  ghdl verify owner/repo -d repo --check sha1   # compare contents\n")
    verify.set_defaults(func=cmd_verify)

    mirrors = subs.add_parser("mirrors", help="show or probe mirror endpoints")
    opt(mirrors, "repo", nargs="?", help="owner/repo to probe with")
    opt(mirrors, "--ref", default="HEAD")
    opt(mirrors, "--json", action="store_true")
    opt(mirrors, "--timeout", type=float, default=None)
    opt(mirrors, "--token", default=None)
    opt(mirrors, "--api-mirror", default=None)
    opt(mirrors, "--cache-dir", default=os.path.join(tempfile.gettempdir(), "ghdl-cache"))
    opt(mirrors, "--no-cache", action="store_true")
    opt(mirrors, "--config", default=None)
    opt(mirrors, "--no-config", action="store_true")
    mirror_options(mirrors)
    mirrors.set_defaults(func=cmd_mirrors)

    doctor = subs.add_parser("doctor", help="check python, git, API, mirrors and disk")
    opt(doctor, "repo", nargs="?", help="owner/repo to test the network with")
    opt(doctor, "--ref", default="HEAD")
    opt(doctor, "--timeout", type=float, default=None)
    opt(doctor, "--token", default=None)
    opt(doctor, "--api-mirror", default=None)
    opt(doctor, "--mirror", "--mirrors", dest="mirror", action="append", default=None)
    opt(doctor, "--pin", default=None)
    opt(doctor, "--mirror-strategy", default=None)
    opt(doctor, "--json", action="store_true", help="help.json")
    doctor.set_defaults(func=cmd_doctor, cache_dir=None, no_cache=True)

    attach = subs.add_parser("attach", help="add .git to a tree downloaded by ghdl")
    common(attach)
    opt(attach, "-d", "--dest", default=None,
        help="directory holding the downloaded tree (default: ./<repo>)")
    opt(attach, "--remote", default=None,
        help="help.remote")
    opt(attach, "--force", action="store_true", help="help.force")
    opt(attach, "--yes", action="store_true", help="help.yes")
    opt(attach, "--quiet", action="store_true")
    attach.set_defaults(func=cmd_attach, mirror=None)

    init = subs.add_parser("init", help="write a starter ghdl.toml")
    opt(init, "path", nargs="?", default=config_mod.FILENAME)
    opt(init, "--force", action="store_true")
    init.set_defaults(func=cmd_init, mirror=None)

    parser._ghdl_subs = [get, listing, verify, mirrors, doctor, attach, init]
    return parser


def main(argv: list[str] | None = None) -> int:
    global _LANG
    force_utf8_streams()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(CARD)
        return 0
    if "--help-all" in argv:
        build_parser(advanced=True).print_help()
        for sub in getattr(build_parser(advanced=True), "_ghdl_subs", []):
            print("\n" + "=" * 78)
            sub.print_help()
        return 0

    preset = _prescan_lang(argv)
    if preset in messages.LANGS:
        _LANG = preset
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "func", None) is None:
        parser.print_help()
        return 0

    try:
        config_mod.apply(args)
    except config_mod.ConfigError as exc:
        print(m("err.config", err=exc), file=sys.stderr)
        print(m("err.config_hint"), file=sys.stderr)
        return 2

    if args.lang and args.lang != _LANG:
        _LANG = args.lang
        parser = build_parser()          # rebuild so help/errors use the chosen language
        args = parser.parse_args(argv)
        config_mod.apply(args)

    if getattr(args, "repo", None):
        args.owner, args.repo, ref_from_url = parse_repo(args.repo)
        if ref_from_url and args.ref == "HEAD":
            args.ref = ref_from_url
    if getattr(args, "timeout", None) is None:
        args.timeout = 60.0

    try:
        return args.func(args)
    except api_mod.ApiError as exc:
        print(m("err.api", err=exc), file=sys.stderr)
        print(m("err.api_hint"), file=sys.stderr)
        return 2
    except gitmeta.AttachError as exc:
        print(m("err.attach", err=exc), file=sys.stderr)
        print(m("err.attach_hint"), file=sys.stderr)
        return 2
    except mirrors_mod.MirrorSpecError as exc:
        print(m("err.mirror", err=exc), file=sys.stderr)
        print(m("err.mirror_hint"), file=sys.stderr)
        return 2
    except config_mod.ConfigError as exc:
        print(m("err.config", err=exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n" + m("interrupted"), file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
