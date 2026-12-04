# Текст из видео по ссылке

Даёшь ссылку на Instagram Reels или YouTube (и Shorts, и TikTok) и получаешь текст того, что говорят в видео.

## Установка (один раз)

Нужны Python 3.9+ и ffmpeg (`brew install ffmpeg` на Mac, `winget install ffmpeg` на Windows).

```bash
pip install -r requirements.txt
```

## Использование

```bash
python extract_text.py https://www.instagram.com/reel/XXXX/
python extract_text.py https://youtu.be/XXXX https://www.youtube.com/shorts/YYYY
python extract_text.py -f links.txt          # много ссылок, по одной на строку
```

Текст печатается в консоль и сохраняется в `transcripts/<платформа>_<id>.md`
(название, автор, ссылка, текст из видео, подпись к посту).

## Как он достаёт текст

1. **YouTube**: берёт готовые субтитры (сначала авторские, потом автоматические). Это занимает секунды.
2. **Если субтитров нет или ссылка из Instagram/TikTok**: скачивает только звук и распознаёт речь
   на твоём компьютере через Whisper. Это бесплатно и без ключей. При первом запуске скачивается модель (~500 МБ).

## Полезные опции

| Опция | Что делает |
|---|---|
| `--cookies-from-browser chrome` | Если Instagram просит вход. Берёт твою сессию из браузера |
| `--whisper` | Всегда распознавать звук, даже если есть субтитры |
| `--model medium` | Точнее, но медленнее (`tiny`, `base`, `small` (по умолчанию), `medium`, `large-v3`) |
| `--language ru` | Подсказать язык, если автоопределение ошибается |
| `-q` | Не печатать текст, только сохранить файл |
