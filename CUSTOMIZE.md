# 把 PDA 改成你自己的

[English](CUSTOMIZE.en.md)

PDA 是一条基线，不是成品。这页的每个例子都能直接复制去用，从最简单的开始，前五样不用改 PDA 的代码。

**先开一个试验田。** 换一个设置文件夹启动，怎么折腾都不影响平时用的那份：

```bash
PDA_HOME=~/.pda-play bash start.sh --web
```

下面写的 `~/.pda/`，这时就换成 `~/.pda-play/`。

| 想改什么 | 改哪里 | 要重启吗 |
|---|---|---|
| [助手的脾气和权限](#1-捏一个助手) | `~/.pda/config.yaml` | 不用 |
| [教它你的做法](#2-把你的做法写成技能) | `~/.pda/skills/` | 不用 |
| [给它一个新工具](#3-给它一个工具) | `~/.pda/tools/` | 不用 |
| [看板上放你关心的数](#4-加一个看板面板) | `~/.pda/panels/` | 不用 |
| [组一个团队](#5-组一个团队) | `~/.pda/orgs/` | 不用 |
| [换脸和颜色](#6-换脸和颜色) | `pda/static/` | 桌面窗口自动刷新 |
| [更深的地方](#7-再往里改) | `pda/`、`desktop/` | 桌面窗口自动重启 |

## 1. 捏一个助手

一个助手 = 一段规矩 + 它能碰的东西。在 `config.yaml` 的 `assistants:` 下面加一段：

```yaml
  - id: contracts
    name: 看合同
    tools: [files]
    instruction: |
      你帮我看合同。先列对我不利的条款，再列没写清楚的地方，都标出在第几条。
      不确定的就说不确定，不要替我做决定。
```

`tools` 决定它能碰什么：`files` 读写文件、`shell` 执行命令、`web` 查资料、`skills` 技能、`custom` 你写的工具、`mcp:名字` 外部工具服务。上面这个只给了 `files`，它就上不了网，也跑不了命令。想固定用某个模型，再加一行 `model: 模型的 id`。

什么事先问你、什么事直接做，在同一个文件的 `permissions:` 里。

## 2. 把你的做法写成技能

技能就是一页说明书，助手遇到对应的事会自己去读。存成 `~/.pda/skills/weekly-report/SKILL.md`：

```markdown
---
name: weekly-report
description: 写周报。用户说「写周报」或要总结这一周时使用。
---

# 写周报

1. 读当前文件夹里这周改过的文件，不要凭印象写。
2. 分三段：做完了什么、卡在哪里、下周做什么。每段最多三条。
3. 每条先写结果，再写数字；没有数字就不写「大幅」「显著」。
4. 存成 `周报-日期.md`。
```

文件夹名要和 `name` 一样，用小写英文和短横线。`description` 最重要，助手靠它判断什么时候用。也可以在对话里打 `/weekly-report` 点名。

别人的技能在「设置 → 能力 → 技能」里装，装完改成你的做法就行，它就是一个文本文件。

## 3. 给它一个工具

技能教它怎么做，工具让它多一只手。写一个普通的 Python 函数，存成 `~/.pda/tools/mine.py`：

```python
from datetime import date


def workdays_left(year: int, month: int, day: int) -> dict:
    """算从今天到某一天还有几个工作日（周一到周五，不含节假日）。

    Args:
        year: 年
        month: 月
        day: 日
    """
    end, today = date(year, month, day).toordinal(), date.today().toordinal()
    return {"days": sum(date.fromordinal(d).weekday() < 5 for d in range(today + 1, end + 1))}
```

函数名、参数类型和说明都会给模型看，写清楚它才会用。默认用之前会先问你，想放行就在 `permissions:` 里写 `workdays_left: auto`，放在 `"*": ask` 前面。

这些函数不在沙箱里跑，只放你信得过的代码。

## 4. 加一个看板面板

看板要数据，你就写个函数把数据交给它。存成 `~/.pda/panels/mine.py`：

```python
import shutil
from datetime import date


def today() -> dict:
    disk = shutil.disk_usage("/")
    left = (date(date.today().year, 12, 31) - date.today()).days
    return {
        "metrics": [
            {"label": "今年还剩", "value": left, "unit": "天"},
            {"label": "硬盘可用", "value": round(disk.free / 1e9), "unit": "GB"},
        ],
        "markdown": "今天先做最难的那件。",
    }
```

到「看板 → 添加面板 → 自己写的脚本」里选 `mine.today`。函数可以返回 `metrics`（数字）、`items`（列表）、`markdown`（文字）里的任意几样。

## 5. 组一个团队

一个文件就是一套架构。存成 `~/.pda/orgs/launch.yaml`：

```yaml
name: 发布小组
about: 写介绍，再由没参与的人挑错
chief: {duty: 先问清楚发给谁看，再派活。}
teams:
  - name: 文案组
    duty: 写出能直接发的东西
    members:
      - {name: 写手, duty: 写一版介绍，不超过 300 字，不用形容词堆砌。, tools: [files]}
      - {name: 挑刺, duty: 没参与写，专找夸大和说不清的地方，只列问题。, tools: [files]}
```

在「设置 → 团队」里能看到组织图，也能直接在图上改。给成员加 `local: true`，他就只准用本地模型，适合读敏感资料的人。这个文件可以直接发给朋友用。

## 6. 换脸和颜色

**颜色**在 `pda/static/style.css` 最上面。第一行是浅色，`@media(prefers-color-scheme:dark)` 那行是深色。改这几个就能换一身：

| 变量 | 是什么 | 现在 |
|---|---|---|
| `--fill` | 主色：实心按钮、开关、笑脸底色 | `#c9ff3d` |
| `--fillink` | 压在主色上的字 | `#14161f` |
| `--acc` | 链接、小图标。浅色模式要选深一点的，否则看不清 | `#4a5f00` |
| `--bg` `--side` `--ink` | 背景、侧栏、文字 | |

**脸**有两处：

- 会动的那张在 `pda/static/app.js` 的 `pface()`，三条 SVG 路径：两条 `eye` 是眼睛，一条 `mouth` 是嘴。换掉路径、保留这两个 class，表情动画照样有。
- 图标是 `pda/static/icon.svg` 和 `assets/logo/`；Mac 的 Dock 图标还有 `desktop/icon.icns`，换完重新运行 `zsh make-app.command`。

不想要 PDA 这张脸，就整个换掉，这正是我们希望的。

**名字**：界面里的说法在 `pda/static/lang/`；应用名在 `make-app.command`、`desktop/package.json` 和 `pack/builder.yml`。

## 7. 再往里改

| 想改 | 看这里 |
|---|---|
| 助手怎么跑、怎么问你、怎么派活 | `pda/engine.py` |
| 内置工具、命令沙箱 | `pda/tools.py`、`pda/safe.py` |
| 看板的取数方式 | `pda/panels.py`、`pda/static/dash.js` |
| 界面 | `pda/static/`，原生 JS，没有打包步骤，改完就看到 |
| 窗口、通知、终端 | `desktop/` |

桌面窗口开着时会盯着代码：改界面自动刷新，改 Python 自动重启引擎；新代码跑不起来就继续用旧的，并告诉你哪里错了。改完跑一遍：

```bash
.venv/bin/pip install -r tests/requirements.txt && .venv/bin/python -m pytest tests
```

改沙箱和确认那部分要小心，它们是防止助手闯祸的最后一道。

## 许可

Apache 2.0：随便用、随便改、可以商用，不用问我们。再发布时保留 `LICENSE` 和 `NOTICE`，改过的文件注明改过。

不用 PDA 也没关系。看看它怎么做的，然后动手做一个你自己的。
