#!/bin/zsh -l
# 双击启动。第一次会安装依赖，需要几分钟。加 --web 则只用浏览器，不装 Electron。
set -e
cd "$(dirname "$0")"
PY=""
for p in python3.13 python3.12 python3.11 python3; do
  if command -v $p >/dev/null && $p -c 'import sys; sys.exit(not (3,11) <= sys.version_info[:2] <= (3,13))' 2>/dev/null; then PY=$p; break; fi
done
if ! .venv/bin/python -c '' 2>/dev/null; then
  [ -n "$PY" ] || { echo "需要 Python 3.11–3.13，可以运行：brew install python@3.13"; exit 1; }
  $PY -m venv .venv
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
  echo "正在安装 Python 依赖…"
  .venv/bin/python -m pip install -q -r requirements.txt
  cp requirements.txt .venv/installed.txt
fi
if [ "$1" = "--web" ]; then exec .venv/bin/python -m pda --open; fi
command -v npm >/dev/null || { echo "没找到 Node.js，改用浏览器打开"; exec .venv/bin/python -m pda --open; }
if [ ! -d desktop/node_modules/electron/dist ]; then
  echo "正在安装桌面外壳…"
  (cd desktop && npm install --no-audit --no-fund && node node_modules/electron/install.js)
fi
cd desktop && exec ./node_modules/.bin/electron .
