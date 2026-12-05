#!/bin/bash
# Бот запускается сам в фоне при входе в Mac, без окна Терминала.
# Повторный запуск этого файла = перезапуск бота + обновление yt-dlp.
cd "$(dirname "$0")"
DIR="$(pwd)"
LABEL="com.videotextbot"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

if [ ! -d .venv ]; then
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || exit 1
fi
.venv/bin/pip install -q -U yt-dlp

pkill -f "venv/bin/python.*bot\.py" 2>/dev/null; sleep 1   # остановить бот, запущенный вручную
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$DIR/.venv/bin/python</string><string>-u</string><string>$DIR/bot.py</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$DIR/bot.log</string>
  <key>StandardErrorPath</key><string>$DIR/bot.log</string>
</dict></plist>
PL

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
launchctl bootstrap "gui/$(id -u)" "$PLIST" || exit 1
sleep 3
echo "✅ Бот работает в фоне и будет сам запускаться при включении Mac."
echo "   Терминал можно закрыть. Журнал работы: $DIR/bot.log"
tail -3 "$DIR/bot.log" 2>/dev/null
