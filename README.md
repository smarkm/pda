# PDA

**Personal Digital Assistant**，自己用的个人数字助手：写代码、出片、写稿、查资料、定时自动化。

Google ADK 做引擎，模型、提示词、工具和权限都由你配置。

## 启动

需要 Python 3.11–3.13；桌面窗口还需要 Node.js。在终端里进入仓库文件夹，运行：

    zsh start.command          # 桌面窗口
    zsh start.command --web    # 只用浏览器

第一次会自动装依赖。

### 终端

点右上角「终端」或按 ⌃`（Control + 反引号）打开，工作目录是当前对话的文件夹。可以开多个；收起面板后程序继续跑，引擎自动重启也不会断。浏览器模式（`--web`）没有终端。

终端是你自己在用，不经过「执行前确认」和命令沙箱；助手看不到也碰不到它。

### 模型

「设置 → 模型」会列出每个来源实际可用的模型，勾上就会出现在输入框旁的菜单里，对话中途也能换。Ollama 里能用工具的模型默认都显示。

在 `config.yaml` 里引用检测到的模型，写成 `来源::模型名`，例如 `local::qwen3:8b`。

连不上局域网里的模型（例如 `studio.local`），而浏览器能连：多半是 macOS 没给权限。到「系统设置 → 隐私与安全性 → 本地网络」打开 PDA，再重开应用。局域网地址不会走系统代理。

### 放到 Dock

    zsh make-app.command

会在「应用程序」（`~/Applications`）里生成 `PDA.app`，拖到 Dock 即可。它直接运行这个仓库里的代码，改代码不用重新生成；只有挪了仓库、升级 Electron 或换图标时才要再跑一次。

### 改代码自动重启

桌面窗口开着时会盯着仓库：

| 改了什么 | 会怎样 |
|---|---|
| `pda/` 里的 Python、默认配置 | 重启引擎，回到原来的对话 |
| `requirements.txt` | 先装依赖，再重启引擎 |
| `pda/static/` 界面 | 只刷新界面 |
| `desktop/` 外壳 | 整个应用重开（开着终端时会先问） |

正在回复或等你确认时不会重启，做完再说。新代码加载不了时继续用旧版，并提示错误。重启后「本对话都允许」要重新点。

之后到「设置」里填密钥，再点「连接检查」。

## 怎么定制

设置和数据在 `~/.pda/`，不进 git：

| 位置 | 用途 |
|---|---|
| `config.yaml` | 模型、助手、权限、MCP、搜索、定时任务（界面里也能改） |
| `skills/<名字>/SKILL.md` | 技能：一套固定做法的说明，助手需要时自己读 |
| `tools/*.py` | 自己写的工具：带类型和说明的普通 Python 函数 |

默认工作文件夹是仓库里的 `workspace/`（已被 git 忽略），可在 `config.yaml` 里改。

自定义工具的例子，存成 `~/.pda/tools/notes.py`，下一条消息就能用：

    from pathlib import Path

    def add_note(text: str) -> dict:
        """往我的随手记里加一条。

        Args:
            text: 内容
        """
        with open(Path.home() / ".pda/notes.md", "a") as f:
            f.write(f"- {text}\n")
        return {"ok": True}

自定义工具不在命令沙箱里运行，只放你信任的代码。

## 安全边界

- 文件工具只能碰当前文件夹；改文件、跑命令、打开网页、MCP 里会产生动作的工具，默认先问你。
- macOS 上命令在 sandbox-exec 里运行，只能写当前文件夹和临时、缓存目录。它仍能读你的其他大部分文件，也能联网，所以确认前请看清命令。
- 用云端模型时，它读到的文件内容会发给该厂商。
- 「撤销」只管助手直接改的文件，命令造成的改动请用 git。

## 代码

    pda/engine.py    ADK 运行、确认、定时
    pda/tools.py     内置工具和沙箱
    pda/config.py    配置和密钥
    pda/discover.py  检测可用模型
    pda/server.py    本机接口
    pda/static/      界面
    desktop/             Electron 外壳、自动重启、终端
    make-app.command     生成 PDA.app

测试：`.venv/bin/pip install pytest && .venv/bin/python -m pytest tests`

## 下一步：接 Codex CLI / OpenCode

在 `tools/` 里加一个工具，用非交互模式在当前项目里启动它，再把结果交回来。确认机制会自动套用。
