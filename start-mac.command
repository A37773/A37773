#!/bin/bash
cd "$(dirname "$0")"
if ! command -v whisper-cli >/dev/null 2>&1; then
  echo "Ставлю whisper.cpp (распознавание речи на Mac)…"
  brew install whisper-cpp || exit 1
fi
if [ ! -d .venv ]; then
  echo "Первый запуск: ставлю библиотеки…"
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || exit 1
fi
.venv/bin/pip install -q -U yt-dlp   # Instagram часто меняется — держим yt-dlp свежим
.venv/bin/python bot.py
