# 保姆级上手（Windows）

> 这份文档假设你：**没装过 Python、没开过 PowerShell、不知道什么是"镜像"**。
> 照着敲就行，每一步都告诉你"应该看到什么"，看到了就往下走。

全程大约 15 分钟（不含真正下载大仓库的时间）。

---

## 目录

1. [装 Python](#1-装-python)
2. [把 ghdl 弄到电脑上](#2-把-ghdl-弄到电脑上)
3. [打开 PowerShell 并进入目录](#3-打开-powershell-并进入目录)
4. [安装并验证](#4-安装并验证)
5. [体检：看看你的网络行不行](#5-体检看看你的网络行不行)
6. [第一次下载（用一个小仓库练手）](#6-第一次下载用一个小仓库练手)
7. [下载大仓库](#7-下载大仓库)
8. [下载中你能做什么](#8-下载中你能做什么)
9. [中断了怎么继续](#9-中断了怎么继续)
10. [检查文件对不对](#10-检查文件对不对)
11. [想改完推回 GitHub](#11-想改完推回-github)
12. [报错对照表](#12-报错对照表)
13. [名词解释](#13-名词解释)

---

## 1. 装 Python

1. 浏览器打开 <https://www.python.org/downloads/>
2. 点黄色大按钮 **Download Python 3.x.x**
3. 双击下载好的安装包
4. ⚠️ **最关键的一步**：安装窗口最下面有个勾选框
   **`Add python.exe to PATH`** —— **一定要勾上**，然后点 `Install Now`
5. 装完点 `Close`

**验证**：按 `Win + R`，输入 `powershell`，回车。在黑窗口里输入：

```powershell
python --version
```

✅ 成功：显示类似 `Python 3.12.4`
❌ 失败：显示 `python : 无法将"python"项识别为 cmdlet...` → 回到第 4 步重装，记得勾 PATH；或者关掉窗口重开一次（PATH 要新窗口才生效）

> 也可以输入 `py --version` 试试，Windows 上 `py` 是 Python 的启动器。

---

## 2. 把 ghdl 弄到电脑上

**方法 A（推荐，需要电脑上有 git）**

```powershell
cd D:\
git clone https://github.com/plainfate/ghdl.git
```

✅ 成功：出现 `Cloning into 'ghdl'...` 然后结束，`D:\ghdl` 目录里有 `README.md`、`ghdl` 文件夹等。

**方法 B（没有 git，用浏览器）**

1. 浏览器打开 <https://github.com/plainfate/ghdl>
2. 绿色按钮 **Code** → **Download ZIP**
3. 下载完右键 → **全部解压缩** → 解压到 `D:\`，会得到 `D:\ghdl-main`
4. 把文件夹改名成 `ghdl`（不改也行，后面路径跟着改）

> 不确定有没有 git？在 PowerShell 里敲 `git --version`。有版本号就说明有；
> 报"无法识别"就用方法 B。

---

## 3. 打开 PowerShell 并进入目录

```powershell
cd D:\ghdl
```

✅ 成功：提示符变成 `PS D:\ghdl>`

⚠️ 三个常见坑：

| 情况 | 现象 | 怎么办 |
|---|---|---|
| 不在 D 盘 | 敲 `cd D:\ghdl` 没反应/还在 C 盘 | 先敲 `D:` 回车，再 `cd \ghdl` |
| 路径有空格 | `cd D:\my project\ghdl` 报错 | 加引号：`cd "D:\my project\ghdl"` |
| 提示找不到路径 | `找不到路径` | 用 `dir` 看看 `D:\` 下到底叫什么名字 |

**确认来对地方了**：

```powershell
dir
```

✅ 应该能看到 `README.md`、`pyproject.toml`、`ghdl`、`tests` 这些。

---

## 4. 安装并验证

```powershell
python -m pip install -e .
```

✅ 成功：最后几行是 `Successfully installed ghdl-1.2.0`

❌ 如果报 `error: Microsoft Visual C++ 14.0 or greater is required`
→ 说明你不是在这个目录里装的，或者装错了东西。回到第 3 步确认 `dir` 能看到 `pyproject.toml`。

**验证**：

```powershell
ghdl --version
```

✅ 成功：`ghdl 1.2.0`

❌ `ghdl : 无法将"ghdl"项识别为...`
→ 用完整写法代替（效果一样）：

```powershell
python -m ghdl --version
```

> 之后文档里凡是 `ghdl xxx`，如果报"无法识别"，都可以换成 `python -m ghdl xxx`。

---

## 5. 体检：看看你的网络行不行

```powershell
ghdl doctor plainfate/Prolet
```

大约 10 秒，会打印一列检查项。**正常的样子**：

```
正常   Python 3.12.4
正常   git：D:\git\Git\cmd\git.EXE
注意   配置：未找到（可选）
     下一步：可选 —— `ghdl init` 会生成模板
正常   磁盘：457.1 GiB 可用（D:\ghdl）

API 端点
正常   https://gh-proxy.org/https://api.github.com (1.2s)
...
镜像
正常   gh-proxy.org        149.4 KB/s  分块=True
正常   gh-proxy.com        122.1 KB/s  分块=True
不可用 direct                0.0 KB/s  分块=False
...
0 个问题
```

**怎么读**：

- `正常` = 好
- `注意` = 不影响使用（比如没配置文件）
- `不可用`（镜像）= 这个镜像挂了，**不用管**，ghdl 会自动用别的
- `失败` = 有问题，看它下面的"下一步"

只要最后是 **`0 个问题`**，就可以继续。如果 API 那一行全是"失败"，看第 12 节。

---

## 6. 第一次下载（用一个小仓库练手）

先拿 GitHub 官方的一个玩具仓库试手，只有 1 个文件、13 字节：

```powershell
cd D:\
ghdl get octocat/Hello-World -o D:\test-hw --yes
```

✅ 成功的样子：

```
正在获取文件列表（约需几秒）…
Hello-World@master  1 个文件，13 B  （策略=failover 镜像数=5）

  目标目录  D:\test-hw
  文件数    1
  总大小    13 B
  剩余空间  457.0 GiB
正在并行探测 5 个镜像…
  gh-proxy.org        149.3 KB/s
  gh-proxy.com        122.1 KB/s
  ...
[100.0%] 13 B/13 B    0.00 MB/s  剩余 0s      1/1 文件  并发 8  队列 0  失败 0  failover:gh-proxy.org

镜像                文件        流量
gh-proxy.org           1         0.0 MiB

1/1 个文件（0 个已存在，0 个失败），13 B/13 B，用时 2s（0.00 MB/s）
位置: D:\test-hw
```

**去确认一下**：打开资源管理器，进 `D:\test-hw`，里面应该有一个叫 `README` 的文件。

> `-o` 是"输出到哪个目录"。`--yes` 是"别问我，直接开始"。
> 不加 `--yes` 的话，它会先列一遍计划，问你 `开始下载？[Y/n]`，敲 `Y` 回车。

---

## 7. 下载大仓库

现在来真的。这个仓库有 8378 个文件、19.55 GB：

```powershell
ghdl get plainfate/Prolet -o D:\Prolet
```

它会先给你看计划：

```
  目标目录    D:\Prolet
  文件数      8378
  总大小      19.55 GiB
  剩余空间    457.1 GiB

  开始下载？[Y/n]
```

**看一眼"剩余空间"够不够**（不够它会直接拒绝，不会开始）。够了就敲 `Y` 回车。

然后屏幕会**切换成全屏界面**（这叫 TUI）：

```
ghdl  Prolet@master                                            下载中  中文
████░░░░░░░░░░░░░░░░░░░░░░░░░░  12.3%   2.40 GiB / 19.55 GiB
9.10 MB/s   剩余 31m02s   1032/8378 文件   并发 41   队列 812   失败 0
──────────────────────────────────────────────────────────────────────
  gh-proxy.org      149.3 KB/s  分块=True   1.2 GiB
▶ gh-proxy.com      122.1 KB/s  分块=True   —
──────────────────────────────────────────────────────────────────────
 事件
 21:04:12  ✓  A 马列毛主义/…pdf  1.2 MiB  gh-proxy.com
──────────────────────────────────────────────────────────────────────
s 切镜像  p 暂停  x 取消  q 退出  f 文件  l 日志  +/- 并发  r 重试  ? 帮助
```

**不用按任何键，它自己会下。** 想退出就按 `q`（下载中要按两次，会提示"再按一次 q 退出"）。

---

## 8. 下载中你能做什么

全屏界面里，直接按单个字母：

| 按 | 会发生什么 |
|---|---|
| `?` | 打开帮助页，再按一次回主界面 |
| `f` | 看文件列表：哪个在下、哪个失败、哪个已完成 |
| `l` | 看日志 |
| `s` | 打开镜像列表，方向键选、回车换 |
| `+` / `-` | 并发 +8 / −8（底栏会显示"并发: 48"） |
| `p` | 暂停；再按一次继续 |
| `x` | 取消（按两次确认） |
| `q` | 退出（按两次确认） |

**看不到全屏界面？** 说明你的终端不支持，它会自动退回"一行行滚动的日志"——这也能用，只是没界面。想要强制用日志模式就加 `--no-tui`。

---

## 9. 中断了怎么继续

随时可以按 `Ctrl + C`，或者关掉窗口。

想继续时，**把同一条命令再敲一遍**：

```powershell
ghdl get plainfate/Prolet -o D:\Prolet
```

它会自动跳过已经下完的文件，最后一行会变成：

```
8378/8378 个文件（8378 个已存在，0 个失败），19.5 GiB/19.5 GiB，用时 2s（0.00 MB/s）
```

> 只有"正在传的那一个文件"会重下，其余都不动。这就是断点续传。

---

## 10. 检查文件对不对

```powershell
ghdl verify plainfate/Prolet -d D:\Prolet
```

✅ 好的样子：

```
已检查 8378 个文件：8378 个正常（19.5 GiB），0 个有问题，用时 3.2 秒
```

想更严格（把每个文件的内容都算一遍哈希，慢一些但更可信）：

```powershell
ghdl verify plainfate/Prolet -d D:\Prolet --verify sha1
```

有问题的文件会列出来，比如：

```
  缺失        D 政治经济学/1-50.docx (87.6 KiB)
```

修法：**再跑一次下载命令**，它只补坏掉的那几个。

---

## 11. 想改完推回 GitHub

`ghdl` 默认只下文件、没有 `.git`（所以快）。想 `commit`/`push`，补一层元数据：

```powershell
ghdl attach plainfate/Prolet -d D:\Prolet `
  --remote https://gh-proxy.org/https://github.com/plainfate/Prolet.git
```

会打印：

```
正在从 https://gh-proxy.org/... 获取 git 元数据
cloning metadata only (no file contents)…
rebuilding the index from HEAD (no downloads)…
hashing 8378 local files — this can take minutes for a large tree…
attached: 8378 files in the index, 0 modified, 0 deleted, 0 untracked
```

**约 2–3 分钟**（本地哈希 19.5 GB，不联网重下）。完成后：

```powershell
cd D:\Prolet
git status            # 应该是空的
git log --oneline     # 能看到完整历史
```

---

## 12. 报错对照表

| 屏幕上看到 | 什么意思 | 怎么办 |
|---|---|---|
| `python : 无法将"python"项识别为...` | 没装 Python 或没勾 PATH | 重装，勾 `Add python.exe to PATH`；然后**重开** PowerShell |
| `ghdl : 无法将"ghdl"项识别为...` | 没安装到命令 | 用 `python -m ghdl ...` 代替 |
| `No module named ghdl` | 没在项目目录，也没安装 | `cd D:\ghdl` 再跑，或重新 `python -m pip install -e .` |
| `找不到路径` | `cd` 的路径写错了 | `dir` 看看真实名字；路径有空格要加引号 |
| `连不上 GitHub API` | 网络/反代不通 | 加 `--api-mirror https://gh-proxy.org/https://api.github.com` |
| `pass --token` / `rate limit` | GitHub 匿名调用次数用完了（每小时 60 次） | 等一小时，或去 GitHub 设置里生成 token：`ghdl get ... --token ghp_xxx` |
| `没有任何镜像通过探测` | 所有镜像都不通 | 换个网络（手机热点试试），或用 `--mirror` 指定自己的镜像 |
| `空间不足：需要 X，目标盘只剩 Y` | 磁盘放不下 | 换 `-o` 到别的盘，或用 `--include` 只下部分 |
| `N 个文件失败` | 个别文件超时/被拦 | 看 `D:\Prolet\.ghdl\failed.txt`，然后 `ghdl get plainfate/Prolet -o D:\Prolet --retry-failed` |
| 文件名和仓库里不一样（`＊`、`？`） | Windows 不允许这些字符 | 正常现象，对照 `D:\Prolet\.ghdl\renamed.txt` |
| 中文显示成乱码 | 终端编码不是 UTF-8 | 先敲 `chcp 65001` 再运行 |
| 屏幕出现一堆 `[1m`、`←[` 之类 | 终端不支持彩色/光标控制 | 加 `--no-tui` |
| 速度只有 1 MB/s | 可能开了两个窗口同时下 | 只留一个；或在界面里按 `+` 加并发 |
| `already has .git` | 目录里已经有 `.git` | 加 `--force` |
| `git status` 显示几千个 modified | 行尾被转换了 | 在目录里跑 `git config core.autocrlf false`，再 `git rm --cached -r . && git reset --hard` |

---

## 13. 名词解释

| 词 | 意思 |
|---|---|
| **反代 / 镜像** | 别人搭的"中转站"，帮你访问 GitHub。国内直连 GitHub 经常不通，所以要走这些站 |
| **并发** | 同时开几条连接下载。1 条被限速到 0.1 MB/s，64 条就能到 8 MB/s |
| **断点续传** | 中断后再跑，已下完的文件不重下 |
| **校验（size / sha1）** | 检查文件大小 / 内容是否和 GitHub 上一致 |
| **工作树** | 仓库里的那些文件本身，不含 `.git` 历史 |
| **TUI** | 全屏的文字界面（就是上面那个带进度条的界面） |
| **token** | 你在 GitHub 生成的"临时密码"，用来提高 API 调用额度 |

---

## 检查清单

照着走完，这些都应该成立：

- [ ] `python --version` 有版本号
- [ ] `ghdl --version` 显示 `ghdl 1.2.0`
- [ ] `ghdl doctor plainfate/Prolet` 最后是 `0 个问题`
- [ ] 小仓库下载成功，`D:\test-hw\README` 存在
- [ ] 大仓库能进全屏界面，按 `?` 有帮助
- [ ] `Ctrl+C` 后重跑，显示"已存在"而不是从头下
- [ ] `ghdl verify ... -d ...` 显示 0 个有问题

有任何一步不对，把**命令和屏幕上的红字**贴出来，就能定位。
