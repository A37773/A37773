# Бот: текст из видео по ссылке

Кидаешь в Telegram ссылку на Instagram Reels, YouTube или TikTok (можно несколько сразу) и получаешь текст того, что говорят в видео.
По желанию текст сохраняется в Notion, и Claude в проекте SMM берёт его оттуда.

**Бесплатно.** Бот работает на твоём компьютере, речь в текст переводит Groq (бесплатный ключ).
Компьютер почти не нагружается. Если комп выключен, ссылки ждут в Telegram (около суток) и обработаются, когда включишь.

## Установка (один раз, ~15 минут)

1. **Python и ffmpeg**
   - Windows: поставь Python с python.org (галочка «Add to PATH»), потом в терминале `winget install ffmpeg`
   - Mac: `brew install python ffmpeg`
2. **Библиотеки:** в папке проекта выполни `pip install -r requirements.txt`
3. **Бот в Telegram:** напиши @BotFather → `/newbot` → придумай имя → скопируй токен.
4. **Ключ Groq:** console.groq.com → войти → API Keys → Create → скопируй.
5. **Настройки:** скопируй `.env.example` в `.env` и впиши токен и ключ.
6. **Instagram:** войди в Instagram в Chrome (лучше со второго аккаунта) и оставь `COOKIES_FROM_BROWSER=chrome`.
7. **Запуск:** двойной клик по `start-windows.bat` (Windows) или `start-mac.command` (Mac).
8. Напиши боту что угодно: он ответит твоим ID. Впиши его в `.env` в `ALLOWED_USER_IDS` и перезапусти.
   Теперь бот отвечает только тебе.

## Сохранение в Notion (по желанию)

1. notion.so/my-integrations → New integration → скопируй токен в `NOTION_TOKEN`.
2. Открой базу (например «🎬 Референсы видео») → `•••` → Connections → добавь свою интеграцию.
3. ID базы: это длинный код из ссылки на неё (32 символа до `?v=`). Впиши его в `NOTION_DATABASE_ID`.

После этого в проекте SMM можно писать: *«возьми последние 3 ролика из Референсов и перепиши текст под мою тему»*.

## Без бота, из терминала

```bash
python extract_text.py https://www.instagram.com/reel/XXXX/
```
