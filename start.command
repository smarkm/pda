#!/bin/zsh -l
# macOS 上可以双击这个文件启动；内容都在 start.sh 里
cd "$(dirname "$0")"
exec bash start.sh "$@"
