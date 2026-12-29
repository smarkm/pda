#!/bin/zsh -l
# 生成 PDA.app，放进「应用程序」文件夹后可以拖到 Dock。
# 它直接运行这个仓库里的代码，所以平时改代码不用重新生成；
# 只有挪了仓库位置、升级 Electron 或换图标时才需要再跑一次。
set -e
cd "$(dirname "$0")"
REPO="$PWD"
bash start.sh --setup
DEST="$HOME/Applications"; [ -d /Applications/PDA.app ] && DEST=/Applications      # 用户挪过位置就更新原来那个，不多生成一份
OUT="$DEST/PDA.app"; TMP="$(mktemp -d)/PDA.app"
if pgrep -f "PDA.app/Contents/MacOS/" >/dev/null; then echo "PDA 还开着。请先按 ⌘Q 退出，再运行一次。"; exit 1; fi
echo "正在生成 PDA.app…"
ditto desktop/node_modules/electron/dist/Electron.app "$TMP"
P="$TMP/Contents/Info.plist"
for kv in CFBundleName=PDA CFBundleDisplayName=PDA CFBundleIdentifier=local.smark.pda CFBundleIconFile=pda.icns \
          "NSLocalNetworkUsageDescription=用来连接局域网里的模型服务，例如 Ollama。" \
          "NSMicrophoneUsageDescription=用来语音输入和语音聊天。识别在本机进行，声音不上传。"; do
  plutil -replace "${kv%%=*}" -string "${kv#*=}" "$P"
done
# 登记能打开哪些文件，访达的「打开方式」里就会有 PDA；不抢已有的默认应用
.venv/bin/python - "$P" <<'PY'
import json, pathlib, plistlib, sys
p = pathlib.Path(sys.argv[1]); d = plistlib.loads(p.read_bytes())
p.write_bytes(plistlib.dumps({**d, **json.loads(pathlib.Path("pack/doctypes.json").read_text("utf-8"))}))
PY
cp desktop/icon.icns "$TMP/Contents/Resources/pda.icns"
mkdir -p "$TMP/Contents/Resources/app"
.venv/bin/python - "$REPO" "$TMP/Contents/Resources/app" <<'PY'
import json, pathlib, sys
repo, out = sys.argv[1], pathlib.Path(sys.argv[2])
(out / "package.json").write_text(json.dumps({"name": "pda", "productName": "PDA", "version": "0.1.0", "main": "index.js"}))
(out / "index.js").write_text(f"""const main = {json.dumps(repo + "/desktop/main.js")};
if (require('fs').existsSync(main)) require(main);
else {{
  const {{ app, dialog }} = require('electron');
  app.whenReady().then(() => {{ dialog.showErrorBox('找不到 PDA 的代码', main + '\\n\\n仓库挪了位置的话，请在新位置运行 zsh make-app.command'); app.quit(); }});
}}
""")
PY
xattr -cr "$TMP"
codesign --force --deep --sign - "$TMP"      # 改过内容必须重新签名，否则 Apple 芯片上打不开
mkdir -p "$DEST"
rm -rf "$OUT"
mv "$TMP" "$OUT"
touch "$OUT"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$OUT" || true      # 让系统马上认到新登记的文件类型
echo "好了：$OUT"
echo "把它拖到 Dock 即可。"
open -R "$OUT"
