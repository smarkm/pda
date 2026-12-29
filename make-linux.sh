#!/usr/bin/env bash
# 打 Linux 安装包：dist/ 里的 .deb 和 .AppImage，自带 Python 和所有依赖。在 Linux 上运行，打出来的是同一种芯片的包。
#   bash make-linux.sh          两种都打
#   bash make-linux.sh deb      只打 .deb
set -e
cd "$(dirname "$0")"
[ "$(uname -s)" = Linux ] || { echo "需要在 Linux 上运行"; exit 1; }
case "$(uname -m)" in x86_64) ARCH=x64;; aarch64) ARCH=arm64;; *) echo "不支持这种芯片：$(uname -m)"; exit 1;; esac
command -v npm >/dev/null || { echo "没找到 Node.js"; exit 1; }
PY=.venv/bin/python; $PY -c '' 2>/dev/null || PY=python3
UV="$(command -v uv || true)"
if [ -z "$UV" ]; then
  echo "正在准备 uv…"; $PY -m pip install -q --target pack/.uv uv==0.14.0; UV="$PWD/pack/.uv/bin/uv"
fi
[ -x pack/node_modules/.bin/electron-builder ] || (cd pack && npm install --no-audit --no-fund)
$PY pack/stage.py --uv "$UV" --target "linux-$ARCH"
ELECTRON=$($PY -c 'import json; print(json.load(open("desktop/package.json"))["devDependencies"]["electron"])')
rm -rf dist
pack/node_modules/.bin/electron-builder --linux ${1:-deb AppImage} --$ARCH --projectDir build/app --config ../../pack/builder.yml -c.electronVersion="$ELECTRON" --publish never
(cd dist/linux*unpacked/resources/app && ../python/bin/python3 -E -s -B -c 'import pda.server, sherpa_onnx, pandas, trafilatura, keyring; print("自带的 Python 能用")')
echo "好了："; ls -lh dist/*.deb dist/*.AppImage 2>/dev/null
