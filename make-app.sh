#!/usr/bin/env bash
# Linux：把 PDA 放进应用菜单。直接运行这个仓库里的代码，挪了仓库位置再跑一次。（macOS 用 make-app.command）
set -e
cd "$(dirname "$0")"
[ "$(uname -s)" = Linux ] || { echo "macOS 请用 zsh make-app.command"; exit 1; }
bash start.sh --setup
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
mkdir -p "$DATA/applications" "$DATA/icons/hicolor/scalable/apps"
cp assets/logo/pda-icon.svg "$DATA/icons/hicolor/scalable/apps/pda.svg"
esc() { printf '%s' "$1" | sed 's/[\\"`$]/\\&/g; s/%/%%/g'; }
cat > "$DATA/applications/pda.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PDA
Comment=Personal Digital Assistant
Comment[zh_CN]=个人数字助手
Exec=bash "$(esc "$PWD/start.sh")" %F
MimeType=text/plain;text/markdown;text/csv;text/x-python;text/x-script.python;application/json;application/yaml;application/pdf;inode/directory;
Icon=pda
Categories=Utility;Office;
StartupWMClass=PDA
EOF
command -v update-desktop-database >/dev/null && update-desktop-database "$DATA/applications" 2>/dev/null || true
echo "好了，在应用菜单里找 PDA。"
