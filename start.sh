#!/usr/bin/env bash
# 启动 PDA（macOS 和 Linux）。第一次会安装依赖，需要几分钟。
#   bash start.sh           桌面窗口
#   bash start.sh --web     只用浏览器，不装 Electron
#   bash start.sh --setup   只装依赖，不启动
#   bash start.sh 文件      启动并打开这个文件或文件夹
set -e
FILES=(); for f in "$@"; do [ -e "$f" ] && FILES+=("$(cd "$(dirname "$f")" && pwd)/$(basename "$f")"); done      # 要打开的文件或文件夹
cd "$(dirname "$0")"
case "${LC_ALL:-${LC_MESSAGES:-$LANG}}" in zh*|""|C*|POSIX) ZH=1;; *) ZH="";; esac
say() { [ -n "$ZH" ] && printf '%s\n' "$1" || printf '%s\n' "$2"; }      # say 中文 English
LINUX=""; [ "$(uname -s)" = Linux ] && LINUX=1
PY=""
for p in python3.13 python3.12 python3.11 python3; do
  if command -v $p >/dev/null && $p -c 'import sys; sys.exit(not (3,11) <= sys.version_info[:2] <= (3,13))' 2>/dev/null; then PY=$p; break; fi
done
if ! .venv/bin/python -c 'import pip' 2>/dev/null; then
  if [ -z "$PY" ]; then
    [ -n "$LINUX" ] && say "需要 Python 3.11–3.13，用系统的软件管理器安装，例如：sudo apt install python3 python3-venv" "PDA needs Python 3.11 to 3.13. Install it with your package manager, for example: sudo apt install python3 python3-venv" || say "需要 Python 3.11–3.13，可以运行：brew install python@3.13" "PDA needs Python 3.11 to 3.13. You can run: brew install python@3.13"
    exit 1
  fi
  $PY -m venv --clear .venv || { rm -rf .venv; [ -n "$LINUX" ] && say "缺少 venv，运行：sudo apt install $(basename $PY)-venv，然后重试" "venv is missing. Run: sudo apt install $(basename $PY)-venv, then try again"; exit 1; }
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
  say "正在安装 Python 依赖…" "Installing Python packages…"
  .venv/bin/python -m pip install -q -r requirements.txt
  cp requirements.txt .venv/installed.txt
fi
if [ -n "$LINUX" ]; then
  why=$(.venv/bin/python -c 'from pda import tools; print(tools.sandbox_problem())' 2>/dev/null || true)
  [ -z "$why" ] || say "注意：命令沙箱现在用不了，助手暂时不能执行命令，其他功能正常。" "Note: the command sandbox is not available, so the assistant cannot run commands for now. Everything else works. See Linux in MANUAL.md."; printf '%s\n\n' "$why"
fi
if [ "$1" = "--web" ]; then exec .venv/bin/python -m pda --open; fi
command -v npm >/dev/null || { say "没找到 Node.js。安装后重试，或用 --web 在浏览器里打开" "Node.js was not found. Install it and try again, or use --web to open PDA in a browser"; exit 1; }
if [ ! -d desktop/node_modules/electron/dist ]; then
  say "正在安装桌面外壳…" "Installing the desktop shell…"
  (cd desktop && npm install --no-audit --no-fund && node node_modules/electron/install.js)
fi
if [ -n "$LINUX" ] && [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null)" = 1 ]; then
  box="$PWD/desktop/node_modules/electron/dist/chrome-sandbox"
  if [ "$(stat -c '%u %a' "$box")" != "0 4755" ]; then
    printf '这个系统（Ubuntu 23.10 以后）要先允许 Electron 使用自己的沙箱，运行一次这两行再重试：\n  sudo chown root:root "%s"\n  sudo chmod 4755 "%s"\n或者用 --web 在浏览器里打开。\n' "$box" "$box"
    exit 1
  fi
fi
[ "$1" = "--setup" ] && exit 0
cd desktop && exec ./node_modules/.bin/electron . ${FILES[@]+"${FILES[@]}"}
