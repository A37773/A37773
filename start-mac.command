#!/bin/bash
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Первый запуск: ставлю библиотеки…"
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || exit 1
fi
.venv/bin/pip install -q -U yt-dlp   # Instagram часто меняется — держим yt-dlp свежим
.venv/bin/python bot.py
