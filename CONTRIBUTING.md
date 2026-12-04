# 参与开发

谢谢你看这个项目。它刻意保持很小：**只用标准库**、没有构建步骤、没有 JS 工具链。请继续保持这一点。

## 开发环境

```bash
git clone <你的 fork>
cd ghdl
python -m unittest discover -s tests -v     # 105 个测试，不需要联网
python -m ghdl --help
```

没有 `requirements.txt`。如果某个改动需要运行时第三方依赖，那基本超出了本项目的范围。
仅开发用的工具（ruff / build / twine）在 `[project.optional-dependencies].dev` 里。

## 目录结构

```
ghdl/
  cli.py        参数解析与六个子命令
  api.py        GitHub REST：ref → tree → blob，多端点 failover + 磁盘缓存
  mirrors.py    镜像模板、探测、选择策略、控制文件
  fetch.py      单文件传输：重试、原子改名、分块
  pool.py       worker 池、自适应并发、逐文件状态、报告
  job.py        暂停/取消/重试/snapshot 的包装层（TUI 用它）
  gitmeta.py    `ghdl attach` —— 只拉元数据、重建索引
  paths.py      Windows 安全文件名、长路径、URL 编码
  verify.py     git blob sha1
  messages.py   命令行文案（中文默认，英文可选）
  tui/          终端层、纯函数渲染、主循环、i18n
tests/          每个模块一个文件，另有 TUI 的假键盘端到端测试
docs/           设计说明、目标清单、测试方法
```

## 几条约定

* **渲染器必须是纯函数。** `tui/render.py` 只接收「快照 + 终端能力」，返回若干行字符串；
  不做 I/O、不读时钟、不碰全局变量。这样布局和降级规则才能在没有终端的环境里单测。
* **界面 bug 不能弄丢下载。** 前端只通过 `Job` 操作下载器；`on_event` 回调一律包在
  `try/except` 里，UI 崩了也不影响传输。
* **镜像靠测量，不靠假设。** 新增镜像请加到 `DEFAULT_TEMPLATES`；有硬限制的再加进 `MAX_SIZE`。
* **Windows 是一等公民。** 非法文件名、`MAX_PATH`、CRLF 都在那里咬人，
  相关逻辑集中在 `paths.py` 和 `gitmeta.py`。
* **中文优先。** 用户可见文案进 `messages.py` / `tui/i18n.py`，中文是默认，英文是备选。

## 新增一个镜像

```python
DEFAULT_TEMPLATES = [
    ("my-mirror", "https://my.host/{owner}/{repo}/{ref}/{path}"),
]
```

`{path}` 必填，`{owner}`/`{repo}`/`{ref}` 可选。然后验证：

```bash
python -m ghdl mirrors owner/repo
```

## 测试

* 单元测试不碰网络：`tests/test_pool.py` 起本地 `http.server`；`tests/test_tui.py` 用脚本化键盘。
* `tests/test_gitmeta.py` 需要真实的 `git`，没有就自动 skip。
* 提交前跑全量：`python -m unittest discover -s tests`。

## 提交信息

一行，祈使句，带前缀：`fix: 镜像探测改为并行`、`feat(tui): 文件列表支持搜索`。
「为什么」不明显时补一段正文。

## 许可证

你提交的代码将以 Apache-2.0 发布（见 `LICENSE`），并确认你有权提交它。
