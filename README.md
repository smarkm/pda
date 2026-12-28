# PDA

**Personal Digital Assistant**，自己用的个人数字助手：写代码、出片、写稿、查资料、定时自动化。

Google ADK 做引擎，模型、提示词、工具和权限都由你配置。

## 启动

需要 Python 3.11–3.13；桌面窗口还需要 Node.js。在终端里运行：

    cd ~/PDA
    zsh start.command          # 桌面窗口
    zsh start.command --web    # 只用浏览器

第一次会自动装依赖。之后到「设置」里填密钥，再点「连接检查」。

## 怎么定制

设置和数据在 `~/.pda/`，不进 git：

| 位置 | 用途 |
|---|---|
| `config.yaml` | 模型、助手、权限、MCP、搜索、定时任务（界面里也能改） |
| `skills/<名字>/SKILL.md` | 技能：一套固定做法的说明，助手需要时自己读 |
| `tools/*.py` | 自己写的工具：带类型和说明的普通 Python 函数 |

默认工作文件夹是 `~/PDA/workspace`（已被 git 忽略），可在 `config.yaml` 里改。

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
    pda/server.py    本机接口
    pda/static/      界面
    desktop/             Electron 外壳

测试：`.venv/bin/pip install pytest && .venv/bin/python -m pytest tests`

## 下一步：接 Codex CLI / OpenCode

在 `tools/` 里加一个工具，用非交互模式在当前项目里启动它，再把结果交回来。确认机制会自动套用。
