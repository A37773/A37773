#!/usr/bin/env python3
"""Достаёт текст из видео по ссылке: Instagram Reels, YouTube (и Shorts), TikTok.

1. YouTube: сначала готовые субтитры (быстро, без затрат).
2. Иначе: скачивает только звук и распознаёт речь прямо на компьютере
   через whisper.cpp (бесплатно, без ключей; на Mac использует видеочип).
   По желанию можно распознавать через Groq (TRANSCRIBER=groq в .env).

Используется ботом (bot.py), но можно и из командной строки:
  python extract_text.py https://www.instagram.com/reel/XXXX/
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import requests
import yt_dlp

ROOT = Path(__file__).resolve().parent
SUB_LANGS = ["ru", "en", "uk", "kk", "uz"]
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "whisper-large-v3"
GROQ_MAX_BYTES = 24 * 1024 * 1024  # лимит Groq 25 МБ
CHUNK_SECONDS = 20 * 60
MODELS_DIR = ROOT / "models"
LOCAL_MODEL = "ggml-large-v3-turbo-q5_0.bin"  # ~550 МБ, хорошо понимает русский
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"


def load_env(path: Path = ROOT / ".env") -> None:
    """Простейшая загрузка .env без лишних библиотек."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class Result:
    url: str
    title: str
    author: str
    caption: str
    duration: int | None
    text: str
    source: str


# ---------- субтитры ----------

def vtt_to_text(vtt: str) -> str:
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
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def _pick_sub(subs: dict, langs: list[str]) -> tuple[str, str] | None:
    for lang in langs:
        for k in subs or {}:
            if k == lang or k.startswith(lang + "-"):
                for fmt in subs[k]:
                    if fmt.get("ext") in ("vtt", "srt"):
                        return k, fmt["url"]
    return None


def _fetch_subtitles(info: dict, ydl) -> tuple[str, str] | None:
    langs = SUB_LANGS[:]
    orig = (info.get("language") or "").split("-")[0]
    if orig:
        langs.insert(0, orig)
    for subs, label in ((info.get("subtitles"), "субтитры автора"),
                        (info.get("automatic_captions"), "автосубтитры YouTube")):
        picked = _pick_sub(subs, langs)
        if picked:
            lang, url = picked
            text = vtt_to_text(ydl.urlopen(url).read().decode("utf-8", "replace"))
            if text:
                return text, f"{label} ({lang})"
    return None


# ---------- Groq ----------

def _groq_file(path: Path, key: str, language: str | None) -> str:
    data = {"model": GROQ_MODEL, "response_format": "text"}
    if language:
        data["language"] = language
    with path.open("rb") as f:
        r = requests.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"},
                          data=data, files={"file": (path.name, f)}, timeout=300)
    if r.status_code == 429:
        raise RuntimeError("Groq: превышен бесплатный лимит, попробуй через несколько минут")
    r.raise_for_status()
    return r.text.strip()


def _whisper_bin() -> str:
    for name in ("whisper-cli", "whisper-cpp", "main"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("Не установлен whisper.cpp. Выполни в Терминале: brew install whisper-cpp")


def _local_model() -> Path:
    name = os.environ.get("WHISPER_MODEL") or LOCAL_MODEL
    path = MODELS_DIR / name
    if path.exists():
        return path
    MODELS_DIR.mkdir(exist_ok=True)
    print(f"Скачиваю модель распознавания {name} (один раз, ~0.5–1.5 ГБ)…", file=sys.stderr)
    tmp = path.with_suffix(".part")
    with requests.get(MODEL_URL + name, stream=True, timeout=60) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    tmp.rename(path)
    return path


def transcribe_local(audio: Path, language: str | None = None) -> str:
    wav = audio.with_suffix(".wav")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(audio),
                    "-ar", "16000", "-ac", "1", str(wav)], check=True)
    out = audio.with_name("out")
    subprocess.run([_whisper_bin(), "-m", str(_local_model()), "-f", str(wav),
                    "-l", language or "auto", "-np", "-otxt", "-of", str(out)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    text = out.with_suffix(".txt").read_text(encoding="utf-8", errors="replace")
    return re.sub(r"\s+", " ", text).strip()


def transcribe(audio: Path, language: str | None = None) -> str:
    if (os.environ.get("TRANSCRIBER") or "local").lower() != "groq":
        return transcribe_local(audio, language)
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("Нет GROQ_API_KEY в файле .env")
    if audio.stat().st_size <= GROQ_MAX_BYTES:
        return _groq_file(audio, key, language)
    # длинное видео — режем на куски по 20 минут
    parts_dir = audio.parent / "parts"
    parts_dir.mkdir()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(audio), "-f", "segment",
                    "-segment_time", str(CHUNK_SECONDS), "-c", "copy",
                    str(parts_dir / "p%03d.mp3")], check=True)
    return " ".join(_groq_file(p, key, language) for p in sorted(parts_dir.glob("p*.mp3")))


# ---------- главное ----------

def _ydl_opts() -> dict:
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "noprogress": True}
    if os.environ.get("COOKIES_FROM_BROWSER"):
        opts["cookiesfrombrowser"] = (os.environ["COOKIES_FROM_BROWSER"],)
    cookie_file = ROOT / "cookies.txt"
    if cookie_file.exists():
        opts["cookiefile"] = str(cookie_file)
    return opts


def video_dir() -> Path:
    """Папка для скачанных видео: VIDEO_DIR из .env или ~/Movies/Референсы видео."""
    return Path(os.path.expanduser(os.environ.get("VIDEO_DIR") or "~/Movies/Референсы видео"))


def _writable(*folders: Path) -> Path:
    for folder in folders:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe = folder / ".write_test"
            probe.write_text("ok")
            probe.unlink()
            return folder
        except OSError:
            print(f"Нет доступа к папке {folder}, пробую запасную", file=sys.stderr)
    raise RuntimeError("Не удалось создать папку для сохранения")


def _download(url: str, folder: Path, **extra) -> Path:
    opts = dict(_ydl_opts(),
                outtmpl=str(folder / "%(uploader|video).40B - %(title).60B [%(id)s].%(ext)s"),
                windowsfilenames=True, **extra)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    files = [d.get("filepath") for d in info.get("requested_downloads") or [] if d.get("filepath")]
    if not files:
        raise RuntimeError("Файл не скачался")
    return Path(files[0])


def download_video(url: str) -> Path:
    """Скачивает само видео (mp4, лучшее качество) в папку референсов. Возвращает путь к файлу."""
    folder = _writable(video_dir(), Path.home() / "Movies" / "Референсы видео")
    path = _download(url, folder,
                     # сначала H.264 + AAC — открывается в QuickTime, на iPhone и в любой монтажке
                     format="bv*[vcodec^=avc1]+ba[acodec^=mp4a]/b[vcodec^=avc1]"
                            "/bv*[vcodec^=avc1]+ba/bv*+ba/b",
                     merge_output_format="mp4")
    return ensure_quicktime(path)


def _codecs(path: Path) -> tuple[str, str]:
    def probe(stream: str) -> str:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream,
                            "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True)
        return r.stdout.strip().splitlines()[0] if r.stdout.strip() else ""
    return probe("v:0"), probe("a:0")


def ensure_quicktime(path: Path) -> Path:
    """Если видео в VP9/AV1 (QuickTime показывает только звук) — перекодирует в H.264 + AAC."""
    vcodec, acodec = _codecs(path)
    if vcodec in ("h264", "hevc", "") and acodec in ("aac", "mp3", "alac", ""):
        return path
    out = path.with_name(path.stem + ".h264.mp4")
    audio = ["-c:a", "copy"] if acodec in ("aac", "mp3", "alac") else ["-c:a", "aac", "-b:a", "192k"]
    encoders = (["-c:v", "h264_videotoolbox", "-b:v", "12M"],          # видеочип Mac — быстро
                ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast"])  # запасной вариант
    for enc in encoders:
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path), *enc,
                            "-pix_fmt", "yuv420p", *audio, "-movflags", "+faststart", str(out)])
        if r.returncode == 0 and out.exists() and out.stat().st_size > 0:
            path.unlink(missing_ok=True)
            final = path.with_suffix(".mp4")
            out.rename(final)
            return final
    print(f"Не удалось перекодировать {path.name}, оставляю как есть", file=sys.stderr)
    return path


def download_audio(url: str) -> Path:
    """Скачивает только звук (mp3, 192 кбит/с) в подпапку «Звук» папки референсов."""
    folder = _writable(video_dir() / "Звук", Path.home() / "Movies" / "Референсы видео" / "Звук")
    path = _download(url, folder, format="bestaudio/best",
                     postprocessors=[{"key": "FFmpegExtractAudio",
                                      "preferredcodec": "mp3", "preferredquality": "192"}])
    mp3 = path.with_suffix(".mp3")
    return mp3 if mp3.exists() else path


def fetch_meta(url: str) -> Result:
    """Только название/автор/подпись, без расшифровки (для режима «только видео»)."""
    with yt_dlp.YoutubeDL(_ydl_opts()) as ydl:
        info = ydl.extract_info(url, download=False)
    return _result(url, info, "", "")


def _result(url: str, info: dict, text: str, source: str) -> Result:
    return Result(
        url=url,
        title=(info.get("title") or info.get("id") or "Видео")[:200],
        author=info.get("uploader") or info.get("channel") or "",
        caption=(info.get("description") or "").strip(),
        duration=int(info["duration"]) if info.get("duration") else None,
        text=text,
        source=source,
    )


def extract(url: str, force_audio: bool = False) -> Result:
    base = _ydl_opts()
    with yt_dlp.YoutubeDL(base) as ydl:
        info = ydl.extract_info(url, download=False)
        got = None if force_audio else _fetch_subtitles(info, ydl)

    if got is None:
        with tempfile.TemporaryDirectory() as tmp:
            # моно 32 кбит/с: ~14 МБ на час — экономно и хватает для речи
            opts = dict(base, format="bestaudio/best",
                        outtmpl=str(Path(tmp) / "audio.%(ext)s"),
                        postprocessors=[{"key": "FFmpegExtractAudio",
                                         "preferredcodec": "mp3", "preferredquality": "32"}],
                        postprocessor_args={"extractaudio": ["-ac", "1"]})
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            audio = next(Path(tmp).glob("audio.mp3"))
            engine = "Groq" if (os.environ.get("TRANSCRIBER") or "").lower() == "groq" else "MacBook (whisper.cpp)"
            got = (transcribe(audio, os.environ.get("LANGUAGE") or None), f"распознано: {engine}")

    text, source = got
    return _result(url, info, text, source)


if __name__ == "__main__":
    load_env()
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for u in sys.argv[1:]:
        res = extract(u)
        print(f"# {res.title}\n{res.author} · {res.source}\n\n{res.text}\n")
