<img src="assets/logo/pda-icon.svg" width="96" alt="">

# PDA

**Personal Digital Assistant**，自己用的个人数字助手：写代码、出片、写稿、查资料、定时自动化。

Google ADK 做引擎，模型、提示词、工具和权限都由你配置。

## 启动

支持 macOS 和 Linux。需要 Python 3.11–3.13；桌面窗口还需要 Node.js。在终端里进入仓库文件夹，运行：

    bash start.sh          # 桌面窗口
    bash start.sh --web    # 只用浏览器

第一次会自动装依赖。

### 项目

一个项目绑定一个主文件夹，可以再带几个别的文件夹、一段项目说明、默认助手和模型。在项目里新建的对话会沿用这些设置，项目说明每个对话都会带上。侧栏「项目」旁的「＋」新建；对话的「⋯」里可以移进移出。

### 日志

「设置 → 日志」看引擎和外壳最近发生了什么，可以只看问题、搜索、复制。文件在 `~/.pda/logs`，每份最多约 4 MB；不记录对话内容，密钥会抹掉。

### 终端分屏

把标签拖到终端的左、右、上、下边就分屏，拖回别的标签栏就合并，分隔条可以拖。快捷键：⌘D 左右分，⇧⌘D 上下分，⌥⌘ 加方向键换到旁边那个。布局在界面刷新后保留。标签栏右边的放大按钮（⇧⌘↩）让终端铺满整个应用窗口，再按一次还原；双击标签栏空白处也能放大。

### 重试、编辑和通知

鼠标停在自己的消息上有「编辑」「重试」，最后一条回答下面也有「重试」。会回到那条消息之前重新来，模型看到的历史一起回退；之后改过文件的话，先问要不要撤销。

输入框旁的 `↑ ↓` 是这个对话用掉的输入、输出 token，鼠标停上去看缓存命中和上下文占用。

没在看那个对话时，做完或等你确认会弹系统通知，点一下回到对话。在「设置 → 通知」里开关、试一下。只有桌面版有（`desktop/notify.js`）。

### 语音

输入框右下有两个按钮：

- **麦克风（⌘⇧M）**：听写，说的话变成文字放进输入框，可以改了再发；说着直接按回车就发。
- **声波**：语音聊天，停顿一下就自动发，回答念出来，然后接着听。念的时候按空格打断。要确认的操作仍然要用鼠标点。

第一次用会提示下载识别模型（SenseVoice，155 MB，存在 `~/.pda/models/voice`）。识别在本机跑，声音不上传、不保存（`pda/voice.py`）；朗读用系统自带的声音。语言、停顿、声音、语速在「设置 → 语音」。用麦克风要在系统里允许。

助手要打开网页时，可以选「本对话打开网页都不问」；本机和局域网地址仍会问。

### 看板

侧栏「看板」：把常看的信息放到一起，可以分组；拖标题换位置，拖右下角调大小（双击让高度跟随内容），栏数随窗口宽度变化；点 ↻ 立即刷新；点 ⤢ 或双击标题把一个面板放大到整个看板区，Esc 还原；「⋯」里可以换背景颜色。眼睛图标把内容磨砂，右上角的管全部面板（⌘⇧B），截图、共享屏幕时用。待办点文字就能改，回车保存、⌥ 回车换行；粘贴多行会自动拆成多条。

| 面板 | 说明 |
|---|---|
| 待办 | 存在本机 |
| 新闻 / 职位 | RSS 或 Atom 订阅，可按关键词筛选 |
| 行情 | 多种汇率、金银、原油，点选即可，带近 30 天走势。自己写：`EUR/CNY`、`XAU/MYR/g`、`WTI` |
| 加密货币 / 自定义接口 | 从返回 JSON 的接口取数字，自动记录走势；密钥写成 `{key:名字}`，在「设置 → 密钥」里填 |
| 算力 | 本机 CPU、GPU、内存、磁盘、网络、电池等，和 Ollama、MLX-LM 等模型服务的状态；显示哪些、多久更新都可以选 |
| 定时任务结果 | 某个定时任务最近一次的回答 |
| 自己写的脚本 | `~/.pda/panels/*.py` 里的函数，适合需要登录或计算的数据 |

#### Google Analytics

「Google Analytics」面板列出所有 GA4 网站的实时人数（最近 30 分钟），以及今天、最近 7 天、最近 30 天的访问次数。只读，准备一次即可：

1. 打开 [Google Cloud Console](https://console.cloud.google.com/)，新建或选一个项目，在「API 和服务 → 库」里启用 **Google Analytics Admin API** 和 **Google Analytics Data API**。
2. 在「IAM 和管理 → 服务账号」里新建一个服务账号（不用给角色），进入「密钥 → 添加密钥 → JSON」，会下载一个文件。
3. 把文件放到 `~/.pda/google-analytics.json`，并限制成只有自己能读：

       mv ~/Downloads/下载的文件.json ~/.pda/google-analytics.json
       chmod 600 ~/.pda/google-analytics.json

4. 复制服务账号的邮箱（`…@….iam.gserviceaccount.com`），到 [Google Analytics](https://analytics.google.com/) 的「管理 → 账号 → 账号权限管理」里添加，角色选**查看者**。有几个 GA 账号就各加一次。

先在终端试一下：`.venv/bin/python -m pda.panel_scripts.google_analytics`。这个 JSON 是密钥，不要发给别人或提交到 git。

脚本返回文字，或下面三种内容的任意组合：

    def visits() -> dict:
        return {"metrics": [{"label": "今日访问", "value": 1280, "unit": "次"}],
                "items": [{"title": "热门页面", "url": "https://example.com", "note": "320 次"}],
                "markdown": "补充说明"}

### 定时任务

侧栏「定时任务」：每天、工作日、每周几、每隔几小时或只一次。每次运行会开一个新对话，跑完标成未读；Dock 图标上的数字是未读加等你确认的数量。

- PDA 开着才会跑（关窗口可以，⌘Q 不行）；错过的下次打开后补跑一次。
- 默认改文件、跑命令、打开网页都会停下来等你确认，可以给每个任务单独放开。
- 上一次还没跑完或在等确认时，不会叠加新的一次。

### 文件夹和工具

- 输入框旁的「＋」：给当前对话添加别的文件夹、开关工具。只影响这个对话，忙的时候改则下一条消息起生效。
- 右上角的面板按钮（⌘⇧E）：浏览和搜索这些文件夹，点开可预览文本、Markdown 和图片。「@」把路径引用到输入框，「↗」在访达里显示。
- 在输入框里打 `@` 直接选文件：接着打字筛选（支持缩写，如 `mpy` 找到 `main.py`），↑↓ 选择，回车插入，Tab 进入文件夹，Esc 关闭。
- 文件树和访达一样：单击选中，Shift 连选，⌘ 加选，双击（或悬停时的眼睛图标）打开；选中后按钮出现在顶部，也可以点右键；能一起引用或移到废纸篓。键盘可用方向键、回车、⌘A、⌘⌫、Esc。
- Excel、Word、PDF 可以直接读，也能在面板里预览（扫描件除外）。
- 助手的临时脚本和中间数据放在主文件夹的 `.tmp/`，不进 git，也不列入「改动」；写临时文件不用确认；要问你的命令会把用到的脚本内容给你看。在文件树里可以一键清空。它自己干活要装的 npm 包、虚拟环境也只能装在这里；文件夹本来就是代码项目，或你让它在这里建项目时不受限。
- 添加的文件夹默认可写（改文件前照样会问），点「可写」可换成只读。只读时，文件工具和命令沙箱都不能往里写。

### 终端

点右上角「终端」或按 ⌃`（Control + 反引号）打开，工作目录是当前对话的文件夹。可以开多个；收起面板后程序继续跑，引擎自动重启也不会断。浏览器模式（`--web`）没有终端。

终端是你自己在用，不经过「执行前确认」和命令沙箱；助手看不到也碰不到它。

### 模型

「设置 → 模型 → 添加模型服务」：选 Ollama、MLX-LM / LM Studio / vLLM、OpenAI、Claude、Gemini、DeepSeek、OpenRouter、硅基流动，或任何 OpenAI 兼容接口，填好点「检测」选模型，保存就能用。密钥只存系统钥匙串。它改的就是 `config.yaml`，只动相关的几行，你写的注释会留着；也可以自己改文件。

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

之后到「设置 → 密钥」里填密钥，再到「设置 → 模型」里看能不能连上。

## Linux

- **命令沙箱**用 bubblewrap，规则和 macOS 一致。没装或启动不了时，助手不执行命令，其他功能正常。安装：`sudo apt install bubblewrap`（Fedora 用 `dnf`，Arch 用 `pacman -S`）
- **Ubuntu 23.10 以后**默认限制普通用户使用沙箱，装了还提示启动不了的话：

      sudo apt install apparmor-profiles
      sudo ln -s /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/bwrap
      sudo apparmor_parser -r /etc/apparmor.d/bwrap

- 从源码运行时，Ubuntu 可能还要给 Electron 自己的沙箱授权，`start.sh` 会给出要运行的两行命令；用 `.deb` 安装不需要
- `bash make-app.sh` 把 PDA 放进应用菜单
- 密钥存在系统的密钥环（GNOME 密钥环或 KWallet）；没有的话用环境变量，例如 `DEEPSEEK_API_KEY`
- 朗读需要 `speech-dispatcher` 和 `espeak-ng`；算力面板里的 GPU 支持 NVIDIA
- 和 macOS 不同：关掉窗口就退出，定时任务也停；快捷键用 Ctrl，终端里复制粘贴是 Ctrl+Shift+C / V
- 安装包：`bash make-linux.sh` 生成 `.deb` 和 `.AppImage`（自带 Python）。Ubuntu、Debian 用 `.deb`；AppImage 在 Ubuntu 23.10 以后可能被系统限制打不开

## 打独立安装包（macOS）

平时用不到。想给别的 Mac 用时运行：

```zsh
zsh make-dmg.command
```

生成 `dist/PDA-<版本>-arm64.dmg`，自带 Python 和所有依赖，对方不用装别的东西。只支持 Apple 芯片、macOS 13 以上。版本号在 `desktop/package.json`。

- 只生成文件，不动你平时用的 PDA.app。两者共用 `~/.pda` 和同一个「只开一份」的限制，试用安装包前先退出平时的 PDA
- 安装包里的代码是固定的，不会跟着仓库更新；改了代码要重新打
- 默认配置会换成通用的：去掉 `studio.local`、Films 和出片助手（`pack/stage.py`）。对方的工作文件夹默认是 `~/PDA`
- 不会打进去的：你的 `~/.pda`（对话、配置、技能、脚本）和钥匙串里的密钥

没有证书时打的包，在别的 Mac 上会被系统拦下，要到「系统设置 → 隐私与安全性」点「仍要打开」。真要分发时：

1. 加入 Apple Developer Program（每年 99 美元），创建「Developer ID Application」证书并装进钥匙串
2. 存一次公证用的登录信息：`xcrun notarytool store-credentials pda --apple-id 邮箱 --team-id 团队ID`，按提示输入 App 专用密码
3. `PDA_SIGN="名字 (团队ID)" APPLE_KEYCHAIN_PROFILE=pda zsh make-dmg.command`

分发前还要做的：把 `pack/builder.yml` 里的 `appId` 换成你自己的域名写法（发出去后不要再改）；核对所带依赖的开源许可。目前没有自动更新。

## 官网

在 `docs/`，一个静态页面，中英文按浏览器语言自动选。开源后：

1. 把 `docs/index.html` 里的 `REPO` 改成仓库地址，GitHub 链接和安装命令会跟着变
2. 仓库「Settings → Pages」选 `main` 分支的 `/docs` 文件夹

截图在 `docs/img`（示例数据）。改了中文标题要重新生成标题字体，见 `docs/fonts.py`。字体 ZCOOL QingKe HuangYou、Fredoka、Figtree 均为 OFL 许可。

## 怎么定制

「设置 → 能力」列出助手能做什么：基础能力、技能、工具服务、自己写的工具。每项都能开关，关掉后所有对话都不再把它交给模型。清单按当前配置实时生成（`pda/abilities.py`）。

「技能」页可以添加技能仓库：填 GitHub 的 `owner/repo`、带文件夹的网址，或本机文件夹。搜索框同时搜已安装的和仓库里的；点名字先看内容，再安装。装到 `~/.pda/skills/`，更新要你点「检查更新」；卸载或覆盖时旧文件挪到 `~/.pda/removed-skills/`。只支持公开仓库。技能里的脚本由助手用「执行命令」来跑，沙箱和确认照旧。代码在 `pda/hub.py`。

弹窗按住标题拖动，拖边缘或四角改大小（会记住），双击标题恢复原样。

### 界面语言

「设置 → 语言」切换中文和英文，只换界面的文字；助手用你说的语言回答。

- 代码里直接写中文原文：`$t('保存')`、`` $t`还有 ${n} 个` ``。引擎（Python）里照常写中文，界面显示时再翻
- 译文在 `pda/static/lang/en.json`，左边中文原文，右边译文。加一种语言就放一个 `<代码>.json`，`_name` 写它在菜单里的名字
- 改了界面文字后运行 `python tests/words.py`，会列出还没译的；没译的会直接显示中文

设置和数据在 `~/.pda/`，不进 git：

| 位置 | 用途 |
|---|---|
| `config.yaml` | 模型、助手、权限、MCP、搜索（界面里也能改） |
| `skills/<名字>/SKILL.md` | 技能：一套固定做法的说明，助手需要时自己读 |
| `panels/*.py` | 看板脚本 |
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

- 文件工具只能碰当前文件夹和你给对话添加的文件夹；改文件、跑命令、打开网页、MCP 里会产生动作的工具，默认先问你。
- macOS 上命令在 sandbox-exec 里运行，只能写这些文件夹（只读的除外）和临时、缓存目录。它仍能读你的其他大部分文件，也能联网，所以确认前请看清命令。
- **不用问的命令**（`pda/safe.py`）：每条命令先放进一个更严的沙箱里试，断网、只能写 `.tmp/`、看不到你其他的个人文件和 `.env` 一类的文件，也碰不到别的程序。只读取、分析的命令在这里就做完了，不会问你；要联网或要改你文件的会失败，这时才停下来问，同意后按平常的方式执行。每次启动后第一次用时会先实际验一遍拦不拦得住，不通过就退回每次都问，原因在「设置 → 日志」。想一直都问：配置里 `shell` 的 `safe` 改成 `false`。
- 用云端模型时，它读到的文件内容会发给该厂商。
- 「撤销」只管助手直接改的文件，命令造成的改动请用 git。

## 代码

    pda/engine.py    ADK 运行、确认、定时执行
    pda/tools.py     内置工具和沙箱
    pda/config.py    配置和密钥
    pda/panels.py    看板取数
    pda/docs.py      读 Excel、Word、PDF
    pda/schedule.py  定时任务的时间计算
    pda/files.py     文件浏览和预览
    pda/discover.py  检测可用模型
    pda/server.py    本机接口
    pda/static/      界面
    desktop/             Electron 外壳、自动重启、终端
    make-app.command     生成 PDA.app

测试：`.venv/bin/pip install pytest && .venv/bin/python -m pytest tests`

## 下一步：接 Codex CLI / OpenCode

在 `tools/` 里加一个工具，用非交互模式在当前项目里启动它，再把结果交回来。确认机制会自动套用。
