#!/bin/zsh
# 重新构建并安装 洒脱.app:同步代码到 ~/.satuo,重建 ~/Applications/洒脱.app
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Applications/洒脱.app"

# 1. 同步运行时代码
mkdir -p "$HOME/.satuo/static"
cp "$SRC/redactor.py" "$SRC/server.py" "$HOME/.satuo/"
cp "$SRC/static/index.html" "$HOME/.satuo/static/"

# 2. 重建 .app
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$SRC/mac_app/Info.plist" "$APP/Contents/Info.plist"
cp "$SRC/mac_app/satuo-launch" "$APP/Contents/MacOS/satuo-launch"
chmod +x "$APP/Contents/MacOS/satuo-launch"
cp "$SRC/mac_app/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"

echo "洒脱.app 已更新到 $APP"
