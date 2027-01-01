#!/bin/zsh -l
# 打一个独立安装包：dist/PDA-<版本>-arm64.dmg。自带 Python 和所有依赖，对方不用装任何东西（只支持 Apple 芯片）。
#   zsh make-dmg.command            没有开发者证书也能打，自己留着试用
#   PDA_SIGN="名字 (TEAMID)" APPLE_KEYCHAIN_PROFILE=pda zsh make-dmg.command     正式签名并公证，见 MANUAL.md
# 只生成文件，不安装，也不动你平时用的 PDA.app。
set -e
cd "$(dirname "$0")"
[ "$(uname -m)" = arm64 ] || { echo "需要在 Apple 芯片的 Mac 上运行"; exit 1; }
command -v npm >/dev/null || { echo "没找到 Node.js，可以运行 brew install node"; exit 1; }
PY=.venv/bin/python; $PY -c '' 2>/dev/null || { echo "请先运行一次 bash start.sh"; exit 1; }
if [ -n "$PDA_SIGN" ]; then
  security find-identity -v -p codesigning | grep -qF "Developer ID Application: $PDA_SIGN" || { echo "钥匙串里没有这个证书：Developer ID Application: $PDA_SIGN"; exit 1; }
  [ -n "$APPLE_KEYCHAIN_PROFILE" ] || echo "没设 APPLE_KEYCHAIN_PROFILE：会签名，但不公证，别人打开时仍会被拦"
fi
UV="$(command -v uv || true)"
if [ -z "$UV" ]; then
  echo "正在准备 uv…"; $PY -m pip install -q --target pack/.uv uv==0.14.0; UV="$PWD/pack/.uv/bin/uv"
fi
[ -x pack/node_modules/.bin/electron-builder ] || (cd pack && npm install --no-audit --no-fund)
$PY pack/stage.py --uv "$UV"
ELECTRON=$($PY -c 'import json; print(json.load(open("desktop/package.json"))["devDependencies"]["electron"])')
rm -rf dist
pack/node_modules/.bin/electron-builder --mac --projectDir build/app --config ../../pack/builder.yml -c.electronVersion="$ELECTRON" -c.mac.identity="${PDA_SIGN:--}" --publish never
APP=dist/mac-arm64/PDA.app
codesign --verify --deep --strict "$APP" && echo "签名完整"
# 实际启动自带的引擎模块试一下，缺东西在这里就能发现
(cd "$APP/Contents/Resources/app" && ../python/bin/python3 -E -s -B -c 'import pda.server, sherpa_onnx, pandas, trafilatura, keyring; print("自带的 Python 能用")')
if [ -n "$APPLE_KEYCHAIN_PROFILE" ] && [ -n "$PDA_SIGN" ]; then spctl -a -vv "$APP" || true; fi
echo "好了："; ls -lh dist/*.dmg
