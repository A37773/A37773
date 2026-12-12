#!/usr/bin/env python3
"""Telegram-бот: кидаешь ссылку на Reels / YouTube / TikTok и получаешь текст из видео
и/или само видео (слово «скачай» в сообщении).

Если в .env указаны NOTION_TOKEN и NOTION_DATABASE_ID, текст ещё и сохраняется в Notion,
чтобы Claude в проекте SMM мог взять его оттуда.

Запуск:  python bot.py
"""
from __future__ import annotations

import io
import os
import re
import sys
import time
import traceback

import requests

from extract_text import Result, download_audio, download_video, extract, fetch_meta, load_env

load_env()

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ALLOWED = {x.strip() for x in os.environ.get("ALLOWED_USER_IDS", "").split(",") if x.strip()}
NOTION_TOKEN = os.environ.get("NOTION_TOKEN", "")
NOTION_DB = os.environ.get("NOTION_DATABASE_ID", "")
API = f"https://api.telegram.org/bot{TOKEN}"
URL_RE = re.compile(r"https?://\S+")
MODE_KIND = {"text": "Тема", "video": "Стиль", "both": "Тема + стиль", "audio_text": "Тема"}
HELP = ("Кинь ссылку (Instagram, YouTube, Shorts, TikTok и др.). Можно несколько в одном сообщении.\n\n"
        "Режимы:\n"
        "• просто ссылка или ссылка + задача → текст в Notion\n"
        "• «скачай» → только видео в папку (нравится стиль/монтаж)\n"
        "• «скачай + текст» (или «всё») → и видео, и текст\n"
        "• «звук» / «голос» / «музыка» → только звук (mp3) в папку\n"
        "• «звук + текст» → звук и текст\n\n"
        "Пример: https://www.instagram.com/reel/XXX/ скачай + текст, хук классный")


def detect_mode(comment: str) -> str:
    """text, video, both (видео+текст), audio (только звук), audio_text (звук+текст)."""
    c = comment.lower()
    wants_audio = bool(re.search(r"звук|голос|аудио|музык|mp3|трек", c)) and "видео" not in c
    wants_video = bool(re.search(r"скача|загрузи|download|^видео\b|^🎬|^📥", c))
    wants_all = bool(re.search(r"\bвс[её]\b|\bоба\b|\bи то и (то|другое)\b", c))
    wants_text = "текст" in c
    if wants_audio:
        return "audio_text" if (wants_text or wants_all) else "audio"
    if wants_all or (wants_video and wants_text):
        return "both"
    return "video" if wants_video else "text"
MSG_LIMIT = 3800


# ---------- Telegram ----------

def tg(method: str, files=None, **params):
    params = {k: v for k, v in params.items() if v not in (None, "")}
    r = requests.post(f"{API}/{method}", data=params, files=files, timeout=60)
    data = r.json()
    if not data.get("ok") and method != "getUpdates":
        print(f"Telegram {method}: {data.get('description')}", file=sys.stderr)
    return data


def send(chat_id, text: str, reply_to=None):
    return tg("sendMessage", chat_id=chat_id, text=text, reply_to_message_id=reply_to,
              disable_web_page_preview="true")


def send_file(chat_id, name: str, content: str, caption: str, reply_to=None):
    return tg("sendDocument", chat_id=chat_id, caption=caption[:1000], reply_to_message_id=reply_to,
              files={"document": (name, io.BytesIO(content.encode("utf-8")))})


# ---------- Notion ----------

_notion_schema: dict | None = None


def _notion_headers():
    return {"Authorization": f"Bearer {NOTION_TOKEN}", "Notion-Version": "2022-06-28",
            "Content-Type": "application/json"}


def save_to_notion(res: Result, comment: str = "", mode: str = "text",
                   video_path=None) -> str | None:
    """Создаёт страницу в базе. Сам находит поле-заголовок и поле-ссылку."""
    global _notion_schema
    if not (NOTION_TOKEN and NOTION_DB):
        return None
    if _notion_schema is None:
        r = requests.get(f"https://api.notion.com/v1/databases/{NOTION_DB}",
                         headers=_notion_headers(), timeout=30)
        r.raise_for_status()
        _notion_schema = r.json()["properties"]
    props, url_done, comment_done = {}, False, False
    status_name = os.environ.get("NOTION_STATUS", "Ждёт разбора")
    for name, p in _notion_schema.items():
        t = p["type"]
        if t == "title":
            props[name] = {"title": [{"text": {"content": res.title[:200]}}]}
        elif t == "url" and not url_done:
            props[name] = {"url": res.url}
            url_done = True
        elif t == "rich_text" and comment and not comment_done and "коммент" in name.lower():
            props[name] = {"rich_text": [{"text": {"content": comment[:1900]}}]}
            comment_done = True
        elif t == "select" and name.lower() == "статус":
            if any(o["name"] == status_name for o in p["select"]["options"]):
                props[name] = {"select": {"name": status_name}}
        elif t == "select" and name.lower() == "тип":
            kind = MODE_KIND.get(mode)
            if any(o["name"] == kind for o in p["select"]["options"]):
                props[name] = {"select": {"name": kind}}

    def para(text: str):
        return {"object": "block", "type": "paragraph",
                "paragraph": {"rich_text": [{"text": {"content": text}}]}}

    def chunks(text: str, n: int = 1900):
        return [text[i:i + n] for i in range(0, len(text), n)] or [""]

    meta = f"🔗 {res.url}\n👤 {res.author or '—'} · ⏱ {res.duration or '?'} сек"
    if res.source:
        meta += f" · {res.source}"
    if video_path:
        what = "Звук" if mode.startswith("audio") else "Видео"
        meta += f"\n📁 {what} на маке: {video_path}"
    blocks = [para(meta)]
    if comment:
        blocks.append({"object": "block", "type": "callout",
                       "callout": {"icon": {"emoji": "💬"},
                                   "rich_text": [{"text": {"content": "Задача: " + comment[:1900]}}]}})
    if mode not in ("video", "audio"):
        blocks.append({"object": "block", "type": "heading_2",
                       "heading_2": {"rich_text": [{"text": {"content": "Текст из видео"}}]}})
        blocks += [para(c) for c in chunks(res.text or "(речь не найдена)")]
    if res.caption:
        blocks.append({"object": "block", "type": "heading_2",
                       "heading_2": {"rich_text": [{"text": {"content": "Подпись к посту"}}]}})
        blocks += [para(c) for c in chunks(res.caption)]

    r = requests.post("https://api.notion.com/v1/pages", headers=_notion_headers(), timeout=30,
                      json={"parent": {"database_id": NOTION_DB}, "properties": props,
                            "children": blocks[:100]})
    r.raise_for_status()
    page = r.json()
    rest = blocks[100:]
    while rest:  # Notion принимает не больше 100 блоков за раз
        requests.patch(f"https://api.notion.com/v1/blocks/{page['id']}/children",
                       headers=_notion_headers(), json={"children": rest[:100]}, timeout=30)
        rest = rest[100:]
    return page.get("url")


# ---------- обработка ----------

def handle(msg: dict):
    print(f"Сообщение от {msg.get('from', {}).get('id')}: {(msg.get('text') or '')[:80]}")
    chat_id = msg["chat"]["id"]
    user_id = str(msg.get("from", {}).get("id"))
    text = msg.get("text") or msg.get("caption") or ""

    if not ALLOWED:
        send(chat_id, f"Твой ID: {user_id}\nВпиши его в .env в ALLOWED_USER_IDS и перезапусти бота.")
        return
    if user_id not in ALLOWED:
        return  # чужим молчим

    urls = [u.rstrip(").,") for u in URL_RE.findall(text)]
    comment = re.sub(r"\s+", " ", URL_RE.sub(" ", text)).strip()
    if not urls:
        send(chat_id, HELP)
        return
    mode = detect_mode(comment)

    for i, url in enumerate(urls, 1):
        prefix = f"[{i}/{len(urls)}] " if len(urls) > 1 else ""
        tg("sendChatAction", chat_id=chat_id, action="typing")
        try:
            video_path = None
            if mode in ("video", "both"):
                tg("sendChatAction", chat_id=chat_id, action="upload_video")
                video_path = download_video(url)
            elif mode in ("audio", "audio_text"):
                tg("sendChatAction", chat_id=chat_id, action="upload_voice")
                video_path = download_audio(url)
            with_text = mode in ("text", "both", "audio_text")
            res = extract(url) if with_text else fetch_meta(url)
            notion_url = None
            try:
                notion_url = save_to_notion(res, comment, mode, video_path)
            except Exception as e:  # noqa: BLE001
                print("Notion:", e, file=sys.stderr)
            head = f"{prefix}🎬 {res.title}\n👤 {res.author or '—'}"
            if res.source:
                head += f" · {res.source}"
            if comment:
                head += f"\n💬 {comment[:300]}"
            if video_path:
                size = video_path.stat().st_size / 1_048_576
                what = "Звук" if mode.startswith("audio") else "Видео"
                head += f"\n📥 {what} скачано ({size:.0f} МБ):\n{video_path}"
            if notion_url:
                head += "\n📒 Сохранено в Notion"
            if not with_text:
                send(chat_id, head, msg["message_id"])
                continue
            body = res.text or "(речи в видео не найдено)"
            if len(head) + len(body) + 2 <= MSG_LIMIT:
                send(chat_id, f"{head}\n\n{body}", msg["message_id"])
            else:
                full = f"{res.title}\n{url}\n\n{body}\n\n--- Подпись ---\n{res.caption}"
                send_file(chat_id, f"{res.title[:40]}.txt", full, head, msg["message_id"])
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            err = str(e)
            hint = ""
            if "instagram" in url and any(w in err.lower() for w in ("login", "rate", "cookie", "private")):
                hint = "\n\nInstagram просит вход: проверь COOKIES_FROM_BROWSER в .env (см. README)."
            send(chat_id, f"{prefix}❌ Не получилось: {url}\n{err[:500]}{hint}", msg["message_id"])


def main():
    if not TOKEN:
        sys.exit("Нет TELEGRAM_BOT_TOKEN в файле .env")
    me = tg("getMe")
    if not me.get("ok"):
        sys.exit(f"Telegram не принял токен: {me}")
    print(f"Бот @{me['result']['username']} запущен. Ctrl+C — остановить.")
    offset = 0
    while True:
        try:
            r = requests.get(f"{API}/getUpdates",
                             params={"timeout": 50, "offset": offset}, timeout=70).json()
            for upd in r.get("result", []):
                offset = upd["update_id"] + 1
                if "message" in upd:
                    handle(upd["message"])
        except KeyboardInterrupt:
            break
        except Exception:  # noqa: BLE001 — сеть пропала и т.п.: ждём и продолжаем
            traceback.print_exc()
            time.sleep(5)


if __name__ == "__main__":
    main()
