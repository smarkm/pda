# 功能演进 / Changelog

PDA 是怎么一步步长出来的。每一段对应一次提交。
How PDA grew. Each section matches one commit.

## 开源准备 / Ready to share

2026-12-31

- Apache-2.0 许可证
- 「怎么改成你自己的」中英文说明
- 通用的默认配置

Apache-2.0 license, customization guide in Chinese and English, generic defaults.

## 团队状态、重启续做、语音打断 / Team status, resume, voice interruption

2026-12-31

- 一眼看清谁在忙、谁做完，能单独停一个人
- 程序重启后，总管接着安排没做完的活
- 开口就能打断，手下接着干

See who is busy, stop one member, pick up unfinished work after a restart, interrupt by speaking.

## 团队 / Teams

2026-12-31

- 一个总管带几个团队，架构自己搭、存多套
- 对话里改文件可以选「都不问」，只限这个对话的文件夹

A chief who delegates to teams you design; allow file changes for one chat's folders.

## 更省 token，更顺手 / Fewer tokens, smoother use

2026-12-30

- 工具说明按需才带
- 亮黄绿主题，笑脸会动
- 输入 / 点名用技能；用系统应用打开看不了的文件；登记到访达的「打开方式」

Tool descriptions sent on demand, lime theme, animated face, / to call a skill, system app integration.

## 安全模式和用量 / Safe mode and token usage

2026-12-30

- 只读取、分析的命令在断网的沙箱里直接做，不再问
- 在界面里添加模型服务
- 显示每次用了多少 token

Read-only commands run in an offline sandbox without asking, add model services in the UI, token usage.

## Linux、安装包、官网 / Linux, installers, website

2026-12-30

- 支持 Linux，命令沙箱用 bubblewrap
- 独立安装包和官网

Linux support with a bubblewrap sandbox, standalone installers, website.

## 中英文界面 / Chinese and English interface

2026-12-30

- 界面切换中文和英文，加语言只要一个文件
- 弹窗能拖动、能改大小

Switch interface language, one file per language; movable, resizable dialogs.

## 笑脸 logo、技能仓库、分屏 / The face, skill repositories, split terminal

2026-12-30

- 换成 PDA 笑脸
- 从 GitHub 或本机文件夹安装技能
- 终端分屏、对话内查找、看板磨砂、日志页

New logo, install skills from GitHub or a folder, split terminal, find in chat, blurred panels, logs.

## 语音、重试和通知 / Voice, retry, notifications

2026-12-30

- 听写和语音聊天，识别在本机
- 消息能重试、能编辑
- 做完或等你确认时弹通知

On-device dictation and voice chat, retry and edit messages, system notifications.

## 看板和能力页 / Dashboard and abilities

2026-12-29

- 待办、新闻、行情、算力、自己写的脚本，随意排版
- 一页看清助手会什么，逐项开关

Movable panels for to-dos, feeds, markets, compute and your own scripts; switch abilities on and off.

## 临时文件和文档 / Scratch files and documents

2026-12-29

- 助手的临时文件只放 .tmp，不弄乱你的文件夹
- 直接读 Excel、Word、PDF
- 步骤收成一行，看得出做没做完

Scratch work stays in .tmp, reads Excel, Word and PDF, compact step log.

## 文件面板、项目、定时任务 / File panel, projects, schedules

2026-12-29

- 每个对话可以带多个文件夹，输入 @ 引用文件
- 项目：文件夹、说明、默认助手和模型放一起
- 到点自动跑的定时任务

Folders per chat, @ to cite files, projects, scheduled tasks.

## 启动器、终端、模型检测 / Launcher, terminal, model discovery

2026-12-29

- 放进 Dock 的启动器，改代码自动重启
- 内置终端
- 自动找出 Ollama、MLX-LM 等有哪些模型

Dock launcher with auto-restart, built-in terminal, finds models on Ollama, MLX-LM and others.

## 基础版 / First version

2026-12-29

- 对话、多模型切换、读写文件、执行命令
- 动手前先问，改动能看能撤回
- MCP、技能、自己写的工具

Chat, model switching, file and command tools, approval before acting, undo, MCP, skills, custom tools.
