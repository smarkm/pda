<p align="center"><img src="assets/logo/pda-icon.svg" width="112" alt="PDA 的 logo：字母 P、D、A 拼成的笑脸"></p>

<h1 align="center">PDA</h1>

<p align="center"><b>你的助手，你来捏。</b><br>模型、技能、规矩都由你定。能跑本地模型，动手前先问你。</p>

<p align="center"><a href="https://pda.freecoop.net/zh/">官网</a> · <a href="CUSTOMIZE.md">改成你自己的</a> · <a href="MANUAL.md">说明书</a> · <a href="README.md">English</a></p>

[![看 3 分钟宣传片：PDA 开源了，拿去改](docs/film/readme-zh.webp)](https://pda.freecoop.net/zh/#film)

PDA（Personal Digital Assistant，个人数字助手）是一个开源的桌面助手壳子，支持 macOS 和 Linux。接上模型，教它你的做法，定好它能碰什么。引擎是 [Google ADK](https://github.com/google/adk-python)，窗口是 Electron。

## 为什么做它

- **线上模型每问一句都在花钱。** PDA 能用你自己机器上的模型，需要时再换线上的。
- **有些数据不能传出去。** 用本地模型，再关掉联网工具，对话和文件就留在你的网络里。
- **别人的技能往往不合用。** 这里的每一样都是给你改的，连那张脸也是。

## 能做什么

| | |
|---|---|
| **模型随便换** | Ollama、MLX-LM、Claude、Gemini、DeepSeek、NVIDIA，和任何兼容 OpenAI 接口的服务，对话中途也能换 |
| **先问再做** | 先看改动或命令，再允许或拒绝；改过的文件能退回 |
| **命令关在沙箱里** | 只能写你选的文件夹；只读取、分析的命令断网运行，不打扰你 |
| **多 agent 团队** | 总管把活分给你搭的团队；谁在忙一眼看清，能单独停一个人，重启后接着做 |
| **技能、工具、MCP** | 从 GitHub 装技能，写个 Python 函数就是工具，也能接 MCP 服务 |
| **看板** | 待办、订阅、行情、算力，或者你自己的脚本，放在一页上 |
| **日常干活** | 直接读 Excel、Word、PDF，定时任务，内置终端 |
| **语音** | 听写或直接聊，识别在本机完成，开口就能打断 |

![PDA 的软件团队在干活：总管在等，编码和测试在忙](docs/img/team-zh.webp)

<table><tr>
<td><img src="docs/img/chat-zh.webp" alt="PDA 把要写的对比表给你看，等你点头"></td>
<td><img src="docs/img/board-zh.webp" alt="PDA 看板：行情、待办、算力和每日简报"></td>
</tr></table>

## 开始用

需要 macOS 或 Linux、Python 3.11 到 3.13，桌面窗口还要 Node.js。Windows 还不支持。

```bash
git clone https://github.com/smarkm/pda.git
cd pda
bash start.sh          # 桌面窗口
bash start.sh --web    # 或者只用浏览器，不需要 Node.js
```

第一次会自动装好依赖，要等几分钟。然后选一个模型：

- **本地**：开着 [Ollama](https://ollama.com)，里面至少有一个支持工具调用的模型。到「设置 → 模型」就能看到它。
- **线上**：「设置 → 模型 → 添加模型服务」，填上密钥。密钥存在系统钥匙串，不写进文件。

Linux 上命令在 [bubblewrap](https://github.com/containers/bubblewrap) 里运行：`sudo apt install bubblewrap`。没装的话，除了执行命令，别的都能用。

## 改成你自己的

PDA 是一条基线，不是成品。[CUSTOMIZE.md](CUSTOMIZE.md) 里的例子都能直接复制：捏一个助手、写一个技能、加一个工具、加一个看板面板、组一个团队、换一张脸。前五样不用改 PDA 的代码。

拿去改，改到认不出来最好。不用它也没关系，看看它怎么做的，然后动手做一个你自己的。

## 先说清楚

- PDA 不会替你判断内容敏不敏感。对话发到哪里由你选的模型决定，用线上模型时，它读到的文件也会发过去。
- 你允许执行的命令，仍然能读你的大部分文件、能联网，允许之前请看清楚。
- 「撤销」只管助手直接改的文件，命令造成的改动请用 git。
- 本地模型差别很大，小模型可能漏步骤、用错工具。
- 它还很年轻，更新很勤。平时在 Apple 芯片的 Mac 上用，在 Ubuntu 24.04 上测过。

## 更多

- [MANUAL.md](MANUAL.md)：每个功能的细节
- [CHANGELOG.md](CHANGELOG.md)：它是怎么一步步长出来的
- 欢迎提 issue 和 PR，中文英文都行。提之前先跑一遍测试：`.venv/bin/pip install -r tests/requirements.txt && .venv/bin/python -m pytest tests`

## 许可

[Apache 2.0](LICENSE)。随便用、随便改、可以商用。随仓库分发的第三方文件见 [THIRD_PARTY.md](THIRD_PARTY.md)。PDA 是独立项目，跟 Google 没有关系。
