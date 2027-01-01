<p align="center"><img src="assets/logo/pda-icon.svg" width="112" alt="PDA logo: a smiling face made of the letters P, D and A"></p>

<h1 align="center">PDA</h1>

<p align="center"><b>A desktop AI assistant you build yourself.</b><br>Your models, your skills, your rules. Runs on local models, asks before it acts.</p>

<p align="center"><a href="https://pda.freecoop.net">Website</a> · <a href="CUSTOMIZE.en.md">Make it your own</a> · <a href="README.zh-CN.md">中文</a></p>

[![Watch the 3-minute film: PDA is open source, take it and change it](docs/film/readme-en.webp)](https://pda.freecoop.net/#film)

PDA (Personal Digital Assistant) is an open-source shell for macOS and Linux. Connect a model, teach it how you work, and decide what it may touch. It is built on [Google ADK](https://github.com/google/adk-python) and Electron.

## Why

- **Cloud models cost money on every question.** PDA works with models on your own hardware, and with cloud models when you want one.
- **Some data should not leave.** With a local model and the web tools turned off, your chats and files stay on your network.
- **Other people's skills rarely fit your work.** Everything here is meant to be changed, down to the face.

## What it does

| | |
|---|---|
| **Any model** | Ollama, MLX-LM, Claude, Gemini, DeepSeek, NVIDIA and any OpenAI-compatible server. Switch in the middle of a chat. |
| **Asks first** | See the diff or the command, then allow or deny it. Undo any file edit. |
| **Sandboxed commands** | Commands can only write to folders you chose. Ones that only read run offline, without asking. |
| **Teams of agents** | A chief splits the work among teams you design. Watch who is busy, stop one member, pick up after a restart. |
| **Skills, tools, MCP** | Install skills from GitHub, write a tool as a plain Python function, connect MCP servers. |
| **Dashboard** | To-dos, feeds, markets, compute, or a script of your own, on one page. |
| **Everyday work** | Reads Excel, Word and PDF, runs tasks on a schedule, has a built-in terminal. |
| **Voice** | Dictate or talk. Speech is recognized on your computer, and you can interrupt by speaking. |

![PDA running a software team: the chief waits while the coder and tester work](docs/img/team-en.webp)

<table><tr>
<td><img src="docs/img/chat-en.webp" alt="PDA shows a comparison table it wants to write and waits for approval"></td>
<td><img src="docs/img/board-en.webp" alt="PDA dashboard with markets, to-dos, compute and a daily brief"></td>
</tr></table>

## Get started

You need macOS or Linux, Python 3.11 to 3.13, and Node.js for the desktop window. Windows is not supported yet.

```bash
git clone https://github.com/smarkm/pda.git
cd pda
bash start.sh          # desktop window
bash start.sh --web    # or just your browser, no Node.js needed
```

The first start installs what it needs and takes a few minutes. Then pick a model:

- **Local:** have [Ollama](https://ollama.com) running with at least one model that supports tools. PDA lists what it finds under Settings → Models.
- **Cloud:** Settings → Models → Add, then paste your key. Keys are kept in the system keychain, not in a file.

On Linux, commands run inside [bubblewrap](https://github.com/containers/bubblewrap): `sudo apt install bubblewrap`. Without it, everything works except running commands.

## Make it your own

PDA is a baseline, not a finished product. [CUSTOMIZE.en.md](CUSTOMIZE.en.md) has working examples you can copy: an assistant, a skill, a tool, a dashboard panel, a team, and a new face. The first five need no changes to PDA's code.

Fork it and change it until you can't recognize it. And if PDA isn't for you, see how it works, then build one of your own.

## Know the limits

- PDA does not judge what is sensitive. The model you pick decides where a chat goes, and a cloud model receives the files it reads.
- Approved commands can still read most of your files and use the network. Read a command before you allow it.
- Undo covers files the assistant edited, not what a command did. Use git for that.
- Local models vary a lot. Small ones may miss steps or call tools wrongly.
- It is young and changes often. It is used daily on an Apple silicon Mac, and tested on Ubuntu 24.04.

## More

- [MANUAL.md](MANUAL.md): every feature in detail, in Chinese for now
- [CHANGELOG.md](CHANGELOG.md): how it grew
- Issues and pull requests are welcome, in English or Chinese. Run the tests first: `.venv/bin/pip install -r tests/requirements.txt && .venv/bin/python -m pytest tests`

## License

[Apache 2.0](LICENSE). Use it, change it, sell it. Bundled third-party files are listed in [THIRD_PARTY.md](THIRD_PARTY.md). PDA is an independent project and is not affiliated with Google.
