#!/usr/bin/env python3
"""Достаёт текст из видео по ссылке: Instagram Reels, YouTube (и Shorts), TikTok.

Как работает:
  1. YouTube: сначала берёт готовые субтитры (ручные, потом автоматические) — быстро и бесплатно.
  2. Если субтитров нет (или это Instagram/TikTok): скачивает только звук
     и распознаёт речь локально через Whisper (faster-whisper).
  3. Сохраняет результат в папку transcripts/ в виде .md: название, автор,
     ссылка, подпись к посту и сам текст.

Примеры:
  python extract_text.py https://www.instagram.com/reel/XXXX/
  python extract_text.py https://youtu.be/XXXX https://www.youtube.com/shorts/YYYY
  python extract_text.py -f links.txt              # по одной ссылке на строку
  python extract_text.py URL --cookies-from-browser chrome   # если Instagram просит вход
  python extract_text.py URL --whisper                       # всегда распознавать звук
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    sys.exit("Не установлен yt-dlp. Выполни: pip install -r requirements.txt")

SUB_LANGS = ["ru", "en", "uk", "kk", "uz"]
OUT_DIR = Path(__file__).resolve().parent / "transcripts"


# ---------- субтитры ----------

def vtt_to_text(vtt: str) -> str:
    """Чистый текст из VTT/SRT; убирает таймкоды, теги и повторы автосубтитров."""
    lines: list[str] = []
    for raw in vtt.splitlines():
        line = raw.strip()
        if (not line or line == "WEBVTT" or "-->" in line or line.isdigit()
                or line.startswith(("Kind:", "Language:", "NOTE", "STYLE"))):
            continue
        line = re.sub(r"<[^>]+>", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line and (not lines or lines[-1] != line):
            lines.append(line)
    # автосубтитры YouTube повторяют строки "лесенкой" — склеиваем без дублей
    text = " ".join(lines)
    return re.sub(r"\s+", " ", text).strip()


def pick_sub(subs: dict, langs: list[str]) -> tuple[str, str] | None:
    """Вернёт (язык, url) лучшей дорожки субтитров."""
    if not subs:
        return None
    keys = list(subs)
    for lang in langs:
        for k in keys:
            if k == lang or k.startswith(lang + "-"):
                for fmt in subs[k]:
                    if fmt.get("ext") in ("vtt", "srt"):
                        return k, fmt["url"]
    return None


def fetch_subtitles(info: dict, ydl: "yt_dlp.YoutubeDL") -> tuple[str, str] | None:
    # язык оригинала первым, если известен
    langs = SUB_LANGS[:]
    orig = (info.get("language") or "").split("-")[0]
    if orig:
        langs.insert(0, orig)
    for source, label in ((info.get("subtitles"), "субтитры автора"),
                          (info.get("automatic_captions"), "автосубтитры YouTube")):
        picked = pick_sub(source or {}, langs)
        if picked:
            lang, url = picked
            data = ydl.urlopen(url).read().decode("utf-8", "replace")
            text = vtt_to_text(data)
            if text:
                return text, f"{label} ({lang})"
    return None


# ---------- распознавание речи ----------

_model = None


def transcribe(audio_path: Path, model_size: str, language: str | None) -> tuple[str, str]:
    global _model
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("Не установлен faster-whisper. Выполни: pip install -r requirements.txt")
    if _model is None:
        print(f"  загружаю модель Whisper «{model_size}» (первый раз скачивается)…", file=sys.stderr)
        _model = WhisperModel(model_size, device="auto", compute_type="auto")
    segments, info = _model.transcribe(str(audio_path), language=language, vad_filter=True)
    text = " ".join(s.text.strip() for s in segments)
    return re.sub(r"\s+", " ", text).strip(), f"Whisper {model_size} (язык: {info.language})"


# ---------- основной поток ----------

def process(url: str, args) -> tuple[Path, str]:
    base_opts = {"quiet": True, "no_warnings": True, "noplaylist": True}
    if args.cookies_from_browser:
        base_opts["cookiesfrombrowser"] = (args.cookies_from_browser,)
    if args.cookies:
        base_opts["cookiefile"] = args.cookies

    with yt_dlp.YoutubeDL(base_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        result = None if args.whisper else fetch_subtitles(info, ydl)

    if result is None:
        with tempfile.TemporaryDirectory() as tmp:
            opts = dict(base_opts,
                        format="bestaudio/best",
                        outtmpl=str(Path(tmp) / "audio.%(ext)s"),
                        postprocessors=[{"key": "FFmpegExtractAudio",
                                         "preferredcodec": "mp3",
                                         "preferredquality": "64"}])
            print("  субтитров нет — скачиваю звук и распознаю…", file=sys.stderr)
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            audio = next(Path(tmp).glob("audio.*"))
            result = transcribe(audio, args.model, args.language)

    text, source = result
    title = info.get("title") or info.get("id")
    author = info.get("uploader") or info.get("channel") or ""
    caption = (info.get("description") or "").strip()
    duration = info.get("duration")

    OUT_DIR.mkdir(exist_ok=True)
    slug = re.sub(r"[^\w-]+", "_", f"{info.get('extractor_key', 'video')}_{info.get('id')}")[:80]
    out = OUT_DIR / f"{slug}.md"
    parts = [f"# {title}", "",
             f"- Ссылка: {url}",
             f"- Автор: {author}" if author else None,
             f"- Длительность: {int(duration)} сек" if duration else None,
             f"- Источник текста: {source}", "",
             "## Текст из видео", "", text or "_(речь не найдена)_", ""]
    if caption:
        parts += ["## Подпись / описание", "", caption, ""]
    out.write_text("\n".join(p for p in parts if p is not None), encoding="utf-8")
    return out, text


def main() -> None:
    p = argparse.ArgumentParser(description="Текст из Instagram Reels / YouTube по ссылке")
    p.add_argument("urls", nargs="*", help="ссылки на видео")
    p.add_argument("-f", "--file", help="файл со ссылками, по одной на строку")
    p.add_argument("--whisper", action="store_true", help="не брать субтитры, всегда распознавать звук")
    p.add_argument("--model", default="small",
                   help="модель Whisper: tiny / base / small / medium / large-v3 (по умолчанию small)")
    p.add_argument("--language", default=None, help="язык речи, напр. ru (по умолчанию — авто)")
    p.add_argument("--cookies-from-browser", help="взять вход из браузера: chrome / firefox / safari / edge")
    p.add_argument("--cookies", help="файл cookies.txt (формат Netscape)")
    p.add_argument("-q", "--quiet", action="store_true", help="не печатать текст в консоль")
    args = p.parse_args()

    urls = list(args.urls)
    if args.file:
        urls += [l.strip() for l in Path(args.file).read_text().splitlines()
                 if l.strip() and not l.startswith("#")]
    if not urls:
        p.print_help()
        sys.exit(1)

    failed = 0
    for url in urls:
        print(f"→ {url}", file=sys.stderr)
        try:
            out, text = process(url, args)
            print(f"  ✓ сохранено: {out}", file=sys.stderr)
            if not args.quiet:
                print(f"\n{text}\n")
        except Exception as e:  # noqa: BLE001 — одна ссылка не должна ронять весь список
            failed += 1
            msg = str(e)
            if "login" in msg.lower() or "rate-limit" in msg.lower():
                msg += "\n  Подсказка: добавь --cookies-from-browser chrome (нужен вход в Instagram в этом браузере)"
            print(f"  ✗ ошибка: {msg}", file=sys.stderr)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
