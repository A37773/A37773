#!/bin/bash
# Выключить фоновый бот и убрать его из автозапуска.
LABEL="com.videotextbot"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo "⏹ Бот остановлен и убран из автозапуска."
