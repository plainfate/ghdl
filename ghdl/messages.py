"""User-facing text for the command line (Chinese first, English optional).

The project targets Chinese users: Chinese is the default, English is opt-in via
``--lang en`` or ``GHDL_LANG=en``.  Flag *names* stay English because they are
part of the command syntax.
"""

from __future__ import annotations

STRINGS = {
    "zh": {
        # planning
        "fetching": "正在获取文件列表（约需几秒）…",
        "plan.title": "即将开始",
        "get.header": "{repo}@{ref}  {files} 个文件，{size}  （{policy}）",
        "plan.dest": "目标目录",
        "plan.files": "文件数",
        "plan.size": "总大小",
        "plan.free": "剩余空间",
        "plan.start": "开始下载？[Y/n] ",
        "plan.nospace": "空间不足：需要 {need}，目标盘只剩 {free}",
        "plan.nospace_hint": "换个 -o 目录，或用 --include / --max-size 缩小范围",
        "plan.cancelled": "已取消",
        # mirrors
        "probing": "正在并行探测 {count} 个镜像…",
        "probe.retry": "没有镜像响应快速探测，改为耐心重试…",
        "probe.with": "用 {path}（{size}）探测：",
        "mirrors.none": "没有任何镜像通过探测：",
        "mirrors.none_hint": "下一步：换个网络，或用 --mirror NAME=URL 指定一个可用镜像",
        "mirrors.pin_dead": "指定的镜像 {name} 不可用（{note}）；去掉 --pin 或用 --mirror-strategy failover",
        "mirrors.builtin": "内置镜像：",
        "mirror.ok": "正常",
        "mirror.dead": "不可用",
        "mirror.chunk": "分块",
        "mirrors.hint": "用 --mirror NAME=URL 添加自己的镜像；用 --mirror-strategy 选择调度方式",
        "policy": "策略={strategy}{pinned} 镜像数={count}",
        # download
        "start": "开始下载…（Ctrl+C 可中断，重跑同一条命令会续传）",
        "nothing": "没有匹配的文件 —— 请检查 --include / --exclude / --min-size",
        "retrying": "正在重试 {count} 个之前失败的文件",
        "retry.empty": "没有可重试的文件 —— 失败清单为空或已过期",
        "retry.nolist": "找不到失败清单：{path}",
        "done.location": "位置",
        "done.failed": "{count} 个文件失败 —— 见 {path}",
        "done.retry_hint": "下一步：重跑同一条命令即可重试",
        # verify
        "verify.subset": "只校验上次下载选择过的 {count} 个文件（--all 校验整个仓库）",
        "verify.summary": "已检查 {checked} 个文件：{ok} 个正常（{bytes}），{bad} 个有问题，用时 {secs:.1f} 秒",
        "verify.hint": "下一步：重跑 `ghdl get` 只会补坏掉的文件",
        # doctor
        "doctor.ok": "正常",
        "doctor.warn": "注意",
        "doctor.fail": "失败",
        "doctor.next": "下一步：{hint}",
        "doctor.problems": "{count} 个问题",
        "doctor.api": "API 端点",
        "doctor.mirrors": "镜像",
        "doctor.skip": "（未指定仓库 —— 跳过 API 与镜像检查）",
        "doctor.tip": "提示：ghdl doctor owner/repo",
        "doctor.python": "Python {value}",
        "doctor.git": "git：{value}",
        "doctor.config": "配置：{value}",
        "doctor.config_none": "未找到（可选）",
        "doctor.disk": "磁盘：{free} 可用（{where}）",
        "doctor.notfound": "未安装",
        "doctor.hint_python": "安装 Python 3.10 或更高版本",
        "doctor.hint_git": "只有 `ghdl attach` 需要它",
        "doctor.hint_config": "可选 —— `ghdl init` 会生成模板",
        "doctor.hint_disk": "大仓库需要几十 GiB 空间",
        "doctor.hint_api": "加 --api-mirror 指向可用的端点",
        "doctor.hint_rate": "加 --token 提高匿名 API 限额",
        "doctor.hint_mirror": "不致命：ghdl 会自动选可用镜像",
        "doctor.hint_tree": "检查仓库名，或加 --token",
        "doctor.tree_fail": "无法列出文件树：{err}",
        "mirrors.hint2": "用 --mirror NAME=URL 添加自己的镜像；用 --mirror-strategy 选择调度方式。",
        # attach
        "attach.start": "正在从 {remote} 获取 git 元数据",
        "attach.confirm": "这会替换 {path} 里已有的 .git",
        "attach.continue": "继续？[y/N] ",
        "attach.cancelled": "已取消",
        # errors
        "err.api": "连不上 GitHub API：{err}",
        "err.api_hint": "下一步：运行 `ghdl doctor`；若 API 被墙，加 --api-mirror https://gh-proxy.org/https://api.github.com",
        "err.mirror": "镜像错误：{err}",
        "err.mirror_hint": "下一步：`ghdl mirrors` 列出内置镜像名",
        "err.config": "配置错误：{err}",
        "err.config_hint": "下一步：运行 `ghdl init` 重新生成 ghdl.toml",
        "err.attach": "attach 失败：{err}",
        "err.attach_hint": "下一步：确认已安装 git，且目录是用 `ghdl get` 下载的",
        "interrupted": "已中断 —— 重跑同一条命令即可续传",
        "summary": "{done}/{total} 个文件（{skipped} 个已存在，{failed} 个失败），{bytes}/{total_bytes}，用时 {elapsed}（{rate:.2f} MB/s）",
        "usage.header": "镜像                文件        流量",
        "usage.mirror": "镜像",
        "usage.files": "文件",
        "usage.bytes": "流量",
        # progress labels
        "files": "文件",
        "workers": "并发",
        "queue": "队列",
        "fail": "失败",
        "eta": "剩余",
        # card
        "card": """ghdl {version} —— 面向限速镜像的 GitHub 仓库并行下载器

  三步上手：

    1.  ghdl doctor                       检查网络、镜像和磁盘
    2.  ghdl get owner/repo               下载到 ./<仓库名>
    3.  ghdl verify owner/repo -d <目录>   逐文件校验

  其余都是可选项：`ghdl get --help` 看常用参数，`ghdl --help-all` 看全部。
""",
        # help strings
        "help.repo": "owner/repo、owner/repo@分支，或完整的 github.com 链接",
        "help.ref": "分支/tag/提交（默认：仓库默认分支）",
        "help.include": "通配符，可重复：--include '*.md' --include '*.pdf'",
        "help.exclude": "要跳过的通配符，可重复",
        "help.limit": "只处理前 N 个文件（测试用）",
        "help.timeout": "单次请求超时（秒）",
        "help.api_mirror": "API 被墙时改走反代，例如 https://gh-proxy.org/https://api.github.com",
        "help.dest": "目标目录（默认：./<仓库名>）",
        "help.threads": "并发数：数字或 auto（默认 auto）",
        "help.verify": "已有文件的判定方式（默认 size）",
        "help.yes": "跳过开始前的确认",
        "help.dry_run": "只打印计划，不下载",
        "help.quiet": "不输出进度",
        "help.log": "把进度追加写入这个文件",
        "help.min_size": "跳过小于该大小的文件（可写 10M、1.5G）",
        "help.max_size": "跳过大于该大小的文件（可写 10M、1.5G）",
        "help.retry_failed": "只重试 DEST/.ghdl/failed.txt 里记录的文件",
        "help.no_probe": "跳过镜像探测，直接按配置顺序使用",
        "help.lang": "输出语言（默认中文）",
        "help.mirror": "添加镜像：内置名、NAME=URL 模板（必须含 {path}）或裸模板；可重复",
        "help.strategy": "failover（谁快用谁，默认）| rotate（轮流）| pin（只用指定的）",
        "help.pin": "只用这个镜像（等价于 --mirror-strategy pin）",
        "help.json": "机器可读输出",
        "help.force": "替换已有的 .git",
        "help.remote": "元数据来源（默认 github.com/<owner>/<repo>.git）",
    },
    "en": {
        "fetching": "fetching file list (a few seconds)…",
        "plan.title": "about to start",
        "get.header": "{repo}@{ref}  {files} files, {size}  ({policy})",
        "plan.dest": "destination",
        "plan.files": "files",
        "plan.size": "size",
        "plan.free": "free space",
        "plan.start": "start? [Y/n] ",
        "plan.nospace": "not enough space: need {need}, only {free} free",
        "plan.nospace_hint": "choose another -o, or narrow the download with --include / --max-size",
        "plan.cancelled": "cancelled",
        "probing": "probing {count} mirror(s) in parallel…",
        "probe.retry": "no mirror answered the quick probe — retrying patiently…",
        "probe.with": "probing with {path} ({size}):",
        "mirrors.none": "no mirror answered the probe:",
        "mirrors.none_hint": "next: try another network, or pass --mirror NAME=URL",
        "mirrors.pin_dead": "pinned mirror {name} is unreachable ({note}); drop --pin or use --mirror-strategy failover",
        "mirrors.builtin": "built-in mirrors:",
        "mirror.ok": "ok",
        "mirror.dead": "dead",
        "mirror.chunk": "range",
        "mirrors.hint": "add your own with --mirror NAME=URL; choose how they are picked with --mirror-strategy",
        "policy": "strategy={strategy}{pinned} mirrors={count}",
        "start": "starting… (Ctrl+C to stop; rerun the same command to resume)",
        "nothing": "nothing matched — check --include / --exclude / --min-size",
        "retrying": "retrying {count} previously failed file(s)",
        "retry.empty": "nothing to retry — the failed list is empty or stale",
        "retry.nolist": "no failed list at {path}",
        "done.location": "location",
        "done.failed": "{count} file(s) failed — see {path}",
        "done.retry_hint": "next: rerun the same command to retry them",
        "verify.subset": "checking the {count} files selected by the last download (--all for the whole repository)",
        "verify.summary": "checked {checked} files: {ok} ok ({bytes}), {bad} problems in {secs:.1f}s",
        "verify.hint": "next: rerun `ghdl get` — only broken files are refetched",
        "doctor.ok": "OK",
        "doctor.warn": "WARN",
        "doctor.fail": "FAIL",
        "doctor.next": "next: {hint}",
        "doctor.problems": "{count} problem(s)",
        "doctor.api": "API endpoints",
        "doctor.mirrors": "mirrors",
        "doctor.skip": "(no repository given — skipping API/mirror checks)",
        "doctor.tip": "tip: ghdl doctor owner/repo",
        "doctor.python": "python {value}",
        "doctor.git": "git: {value}",
        "doctor.config": "config: {value}",
        "doctor.config_none": "none",
        "doctor.disk": "disk: {free} free at {where}",
        "doctor.notfound": "not found",
        "doctor.hint_python": "install Python 3.10 or newer",
        "doctor.hint_git": "only needed for `ghdl attach`",
        "doctor.hint_config": "optional — `ghdl init` writes a starter file",
        "doctor.hint_disk": "large repositories need tens of GiB",
        "doctor.hint_api": "pass --api-mirror with a reachable base",
        "doctor.hint_rate": "pass --token to raise the anonymous API limit",
        "doctor.hint_mirror": "not fatal: ghdl picks a working mirror automatically",
        "doctor.hint_tree": "check the repository name, or pass --token",
        "doctor.tree_fail": "cannot list the tree: {err}",
        "mirrors.hint2": "Add your own with --mirror NAME=URL; choose how they are picked with --mirror-strategy.",
        "attach.start": "attaching metadata from {remote}",
        "attach.confirm": "this replaces the existing .git in {path}",
        "attach.continue": "continue? [y/N] ",
        "attach.cancelled": "cancelled",
        "err.api": "cannot reach the GitHub API: {err}",
        "err.api_hint": "next: run `ghdl doctor`; if the API is blocked, pass --api-mirror https://gh-proxy.org/https://api.github.com",
        "err.mirror": "mirror error: {err}",
        "err.mirror_hint": "next: `ghdl mirrors` lists the built-in names",
        "err.config": "config error: {err}",
        "err.config_hint": "next: run `ghdl init` to write a fresh ghdl.toml",
        "err.attach": "attach failed: {err}",
        "err.attach_hint": "next: make sure git is installed and the tree came from `ghdl get`",
        "interrupted": "interrupted — rerun the same command to resume",
        "summary": "{done}/{total} files ({skipped} skipped, {failed} failed), {bytes} of {total_bytes} in {elapsed} ({rate:.2f} MB/s)",
        "usage.header": "mirror            files        bytes",
        "usage.mirror": "mirror",
        "usage.files": "files",
        "usage.bytes": "bytes",
        "files": "files",
        "workers": "workers",
        "queue": "queue",
        "fail": "fail",
        "eta": "ETA",
        "card": """ghdl {version} — parallel, resumable downloader for GitHub trees

  Three steps:

    1.  ghdl doctor                      check network, mirrors and disk
    2.  ghdl get owner/repo              download into ./<repo>
    3.  ghdl verify owner/repo -d <repo> confirm every file

  Everything else is optional: `ghdl get --help` shows the common flags,
  `ghdl --help-all` shows every flag.
""",
        "help.repo": "owner/repo, owner/repo@ref or a github.com URL",
        "help.ref": "branch/tag/sha (default: default branch)",
        "help.include": "glob, repeatable: --include '*.md' --include '*.pdf'",
        "help.exclude": "globs to skip, repeatable",
        "help.limit": "stop after N files (testing)",
        "help.timeout": "per-request timeout, s",
        "help.api_mirror": "route the API through a proxy, e.g. https://gh-proxy.org/https://api.github.com",
        "help.dest": "destination directory (default: ./<repo>)",
        "help.threads": "worker threads: a number or 'auto' (default)",
        "help.verify": "existing-file check (default: size)",
        "help.yes": "skip the confirmation prompt",
        "help.dry_run": "print the plan, download nothing",
        "help.quiet": "no progress output",
        "help.log": "append progress lines to this file",
        "help.min_size": "skip files smaller than N bytes",
        "help.max_size": "skip files larger than N bytes",
        "help.retry_failed": "only retry the files listed in DEST/.ghdl/failed.txt",
        "help.no_probe": "skip mirror probing and use the configured order",
        "help.lang": "interface language (default: zh)",
        "help.mirror": "add a mirror: built-in name, NAME=URL_TEMPLATE (must contain {path}) or a bare template; repeatable",
        "help.strategy": "failover (fastest wins, default) | rotate (spread) | pin",
        "help.pin": "use only this mirror (implies --mirror-strategy pin)",
        "help.json": "machine-readable output",
        "help.force": "replace an existing .git",
        "help.remote": "metadata source (default github.com/<owner>/<repo>.git)",
    },
}

LANGS = ("zh", "en")


def t(lang: str, key: str, **kwargs) -> str:
    table = STRINGS.get(lang) or STRINGS["zh"]
    value = table.get(key)
    if value is None:
        value = STRINGS["en"].get(key, key)
    if kwargs and isinstance(value, str):
        try:
            return value.format(**kwargs)
        except (KeyError, IndexError):
            return value
    return value
