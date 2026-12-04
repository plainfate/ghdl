# 怎么测试 ghdl

三层：**自动测试**（32 秒，不需要网络）→ **手动功能测试**（需要网络）→ **验收清单**（发布前逐条勾）。

---

## 1. 自动测试

```powershell
cd D:\pdf\ghdl
python -m unittest discover -s tests -v
```

期望最后三行：

```
Ran 100 tests in ~32s

OK
```

单跑某一组：

```powershell
python -m unittest tests.test_paths -v        # 文件名/长路径/URL 编码
python -m unittest tests.test_verify -v       # git blob sha1
python -m unittest tests.test_mirrors -v      # 镜像模板/策略/控制文件
python -m unittest tests.test_config -v       # ghdl.toml 解析与优先级
python -m unittest tests.test_pool -v         # 下载器（起本地 HTTP 服务）
python -m unittest tests.test_gitmeta -v      # attach（需要 git，否则自动 skip）
python -m unittest tests.test_render -v       # 界面布局（纯函数）
python -m unittest tests.test_tui -v          # 按键/页面切换（假键盘）
```

单跑一个用例：

```powershell
python -m unittest tests.test_tui.AppTest.test_picker_switches_mirror -v
```

**哪些测试不碰网络**：除 `test_gitmeta`（要 git 二进制）外全部离线；`test_pool` 起的是
`127.0.0.1` 的临时 HTTP 服务；`test_tui` 用脚本化键盘，不需要终端。

---

## 2. 手动功能测试（CLI）

### 2.1 不需要网络

```powershell
python -m ghdl                      # 三步上手卡片
python -m ghdl --version            # ghdl 1.2.0
python -m ghdl get --help           # 只显示常用参数
python -m ghdl --help-all           # 全部参数（含 --mirror / --pin / --chunk-*）
python -m ghdl doctor               # 无仓库时的本地自检
python -m ghdl init D:\tmp\ghdl.toml  # 生成配置模板
```

期望：`doctor` 最后是 `0 problem(s)`；`init` 打印 `wrote …`。

### 2.2 需要网络

```powershell
# 最小仓库（1 个文件 13 字节）
python -m ghdl get octocat/Hello-World -o D:\tmp\hw --yes

# 子集 + 确认流程（会问 start? [Y/n]）
python -m ghdl get plainfate/Prolet -o D:\tmp\sub --include "*.md" --limit 10

# 镜像实测
python -m ghdl mirrors plainfate/Prolet
```

期望：`mirrors` 输出每行一个镜像的实测速率与 `range=True/False`。

### 2.3 断点续传

```powershell
python -m ghdl get plainfate/Prolet -o D:\tmp\r1 --include "*.pdf" --limit 30
# 下到一半按 Ctrl+C
python -m ghdl get plainfate/Prolet -o D:\tmp\r1 --include "*.pdf" --limit 30
```

期望：第二次结尾显示 `(N skipped, 0 failed)`，且没有重复下载。

### 2.4 校验

```powershell
python -m ghdl verify plainfate/Prolet -d D:\tmp\r1 --verify sha1
python -m ghdl verify plainfate/Prolet -d D:\tmp\r1 --verify size --limit 5 --json
```

期望：`checked N files, N ok … 0 problems`；`--json` 输出 `{"checked":…,"problems":[]}`。

### 2.5 失败与重试

```powershell
# 故意指定一个死镜像，制造失败
python -m ghdl get plainfate/Prolet -o D:\tmp\fail --include "*.md" --limit 3 `
  --mirror dead=https://127.0.0.1:1/{path} --pin dead --no-probe

# 看失败清单
Get-Content D:\tmp\fail\.ghdl\failed.txt

# 只重试失败项（这次用正常镜像）
python -m ghdl get plainfate/Prolet -o D:\tmp\fail --retry-failed --yes
```

期望：第一次 3 个全失败并写清单；第二次只下那 3 个。

### 2.6 控制文件（运行中改参数）

```powershell
# 一个窗口跑
python -m ghdl get plainfate/Prolet -o D:\tmp\live --include "*.pdf" --limit 200

# 另一个窗口（2 秒内生效，日志里有 control: 行）
Set-Content D:\tmp\live\.ghdl\control "threads 8"
Set-Content D:\tmp\live\.ghdl\control "switch gh-proxy.com"
Set-Content D:\tmp\live\.ghdl\control "pause"
Set-Content D:\tmp\live\.ghdl\control "resume"
```

---

## 3. 手动功能测试（TUI）

**必须在真终端里**（Windows Terminal / PowerShell 窗口 / SSH），不要重定向。

```powershell
python -m ghdl get plainfate/Prolet -o D:\tmp\tui --include "*.pdf" --limit 100 --lang zh
```

按顺序按一遍，每步看现象：

| 按键 | 期望 |
|---|---|
| `?` | 帮助页（按键说明），再按 `?` 回主面板 |
| `f` | 文件页：左侧状态图标、右侧大小/镜像；`↑↓` 滚动；`/` 输入 `pdf` 回车过滤 |
| `F` | 只看失败的；`D` 只看未完成；`A` 全部 |
| `o` | 排序在 path/size/status 间切换 |
| `enter` | 选中行 → 详情页（路径/状态/大小/尝试次数/错误） |
| `r` | 重试选中文件（详情页里也可以） |
| `l` | 日志页，`g`/`G` 跳首尾，`esc` 返回 |
| `s` | 镜像选择器，`↑↓` 选、`enter` 生效（当前会标 `(in use)`） |
| `S` | 回到自动选最快 |
| `+` / `-` | 并发数 ±8，底栏出现提示；`0` 回 8 |
| `p` | 暂停（正在传的传完），再按恢复 |
| `x` | 取消：第一次提示"再按一次"，第二次退出 |
| `t` | 中英切换，**退出后下次仍是这个语言** |
| `q` | 完成后按 q 退出；下载中按 q 需两次确认 |

**降级检查**（这三条决定别人能不能用）：

```powershell
# 1) 非 TTY：应退回逐行日志，且没有 \r
python -m ghdl get plainfate/Prolet -o D:\tmp\plain --include "*.md" --limit 3 --yes | Out-String

# 2) 显式关闭界面
python -m ghdl get plainfate/Prolet -o D:\tmp\notui --include "*.md" --limit 3 --yes --no-tui

# 3) dumb 终端：应退回逐行日志
$env:TERM='dumb'; python -m ghdl get plainfate/Prolet -o D:\tmp\dumb --include "*.md" --limit 3 --yes
```

**窗口缩放**：运行中把窗口拉窄到 60 列、再拉宽，界面应重排且不花屏。

**自动退出**：`--tui-exit-after 5` → 下载完成后 5 秒自动离开全屏。

---

## 4. 手动测试 attach（git 元数据）

```powershell
# 小仓库端到端
python -m ghdl get octocat/Hello-World -o D:\tmp\hw2 --yes
python -m ghdl attach octocat/Hello-World -d D:\tmp\hw2 `
  --remote https://gh-proxy.org/https://github.com/octocat/Hello-World.git

git -C D:\tmp\hw2 status --short     # 应为空
git -C D:\tmp\hw2 log --oneline -1   # 应显示上游提交

# 改一个文件，确认只显示它
"test" | Add-Content D:\tmp\hw2\README
git -C D:\tmp\hw2 status --short     # 只有 README

# 大仓库（已下好的 19.55 GB）
python -m ghdl attach plainfate/Prolet -d D:\pdf\Prolet `
  --remote https://gh-proxy.org/https://github.com/plainfate/Prolet.git
```

期望：大仓库约 2–3 分钟（本地哈希 19.5 GB，不联网重下），结尾打印
`attached: 8378 files in the index, …`，并提示有 11 个被改名的文件。

**验证"没有重下"**：跑之前记一下目录大小，跑完只应增加几十 MB（元数据 + 索引）。

---

## 5. 异常路径（挑着测，别全做）

| 场景 | 怎么造 | 期望 |
|---|---|---|
| 磁盘不足 | `-o` 到一个只剩几百 MB 的分区 | 打印"not enough space…差多少"，退出码 4，不开始下载 |
| 目录不可写 | `-o C:\Windows\System32\x` | 明确报错，不刷栈 |
| API 被限流 | 不填 token 连跑 `ghdl list` 多次 | 提示 `pass --token` |
| 全镜像不通 | 断网后跑 5 秒 | `no mirror answered the probe` + `next:` 提示 |
| 非法文件名 | 下 `plainfate/Prolet` 里带 `*` 的文件 | 存成全角名，`.ghdl/renamed.txt` 有对照 |
| 中断 | 下载中 Ctrl+C | 退出码 130，`.part` 保留，重跑续传 |

---

## 6. CI 上跑什么（本地等价）

GitHub Actions（`.github/workflows/ci.yml`）会做：

```bash
python -m pip install -e .
python -m unittest discover -s tests -v     # 3 OS × 4 Python
python -m ghdl --version && python -m ghdl --help-all
ruff check ghdl tests                       # 只查错误级规则
python -m build && python -m twine check dist/*
```

本地等价（不需要装 ruff/build 也能跑前两条）：

```powershell
python -m pip install -e D:\pdf\ghdl
python -m unittest discover -s tests -v
```

---

## 7. 发布前验收清单

- [ ] `python -m unittest discover -s tests` → 100 tests OK
- [ ] `ghdl doctor owner/repo` → 0 problems
- [ ] 小仓库 `get` → `verify --verify sha1` 全绿
- [ ] 中断后重跑 → 显示 skipped，不重下
- [ ] 失败清单 → `--retry-failed` 只补失败项
- [ ] TUI 十四个键逐个按过，无花屏/无卡死
- [ ] 非 TTY / `--no-tui` / `TERM=dumb` 三种情况都退回逐行日志
- [ ] `attach` 后 `git status` 干净、`git log` 有历史
- [ ] `python -m build` 产物可安装，`ghdl --version` 正常
