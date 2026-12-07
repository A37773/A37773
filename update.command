#!/bin/bash
# Обновить бота из GitHub и перезапустить. Ключи (.env), модель и библиотеки не трогает.
cd "$(dirname "$0")" || exit 1
git pull -q --ff-only || { echo "❌ Не удалось обновить из GitHub"; exit 1; }
.venv/bin/pip install -q -r requirements.txt 2>/dev/null
chmod +x *.command
echo "✅ Код обновлён: $(git log -1 --format='%s')"
./install-autostart.command
