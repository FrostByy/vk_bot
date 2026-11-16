#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
notify_tg.py — дубль постов бота в Telegram-канал (v5.11).

Подключение в боте (в main(), сразу после успешной публикации в ВК):

    # --- v5.11: дубль поста в Telegram (сбой не влияет на ВК) ---
    try:
        import notify_tg
        notify_tg.send_post(text, image_url=img_url)
    except Exception as _tg_e:
        print(f"[tg] сбой отправки в Telegram (не критично): {_tg_e}")

Требует переменные окружения (в Actions — из GitHub Secrets):
  TG_TOKEN    — токен бота от @BotFather (формат 123456789:AA...)
  TG_CHAT_ID  — @имя_канала (публичный) или числовой ID (приватный, вида -100...)

Права: бот должен быть администратором канала с правом «Публикация сообщений».

Картинка уходит методом sendPhoto по URL — Telegram скачивает её сам,
в боте ничего дополнительно загружать не нужно. Лимит подписи к фото —
1024 символа: если текст поста длиннее, сначала уходит фото, затем
полный текст отдельным сообщением.

Локальная проверка (PowerShell):
  $env:TG_TOKEN = "123456789:AA..."
  $env:TG_CHAT_ID = "@my_channel"
  python notify_tg.py "тест поста в Telegram"

Если что-то из переменных не задано — модуль молчит и ничего не ломает.

v5.13.4: добавлены повторные попытки. Обрабатываем 429 (Telegram говорит,
сколько ждать) и 5xx. Сетевые ошибки ретраим с экспоненциальным бэкоффом.
"""

import os
import sys
import json
import time
import urllib.request
import urllib.error
import urllib.parse

TG_API_URL = "https://api.telegram.org/bot{token}/{method}"
CAPTION_LIMIT = 1024


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def configured() -> bool:
    return bool(_env("TG_TOKEN") and _env("TG_CHAT_ID"))


def _call(method: str, params: dict) -> bool:
    """POST к Telegram Bot API. True — метод отработал без ошибки.
    Ретраит 429 (с учётом retry_after), 5xx и сетевые сбои."""
    for attempt in range(1, 4):
        req = urllib.request.Request(
            TG_API_URL.format(token=_env("TG_TOKEN"), method=method),
            data=urllib.parse.urlencode(params).encode(),
            headers={"User-Agent": "VK Giveaways Bot"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                resp = json.loads(r.read())
            if not resp.get("ok"):
                err_code = resp.get("error_code")
                desc = resp.get("description", str(resp))
                if err_code == 429 and attempt < 3:
                    # Telegram сам говорит, сколько секунд подождать
                    wait = resp.get("parameters", {}).get("retry_after", 2 ** attempt)
                    print(f"[tg] {method}: 429 Too Many Requests, пауза {wait}s")
                    time.sleep(wait)
                    continue
                if err_code in (500, 502, 503, 504) and attempt < 3:
                    print(f"[tg] {method}: ошибка сервера {err_code}, "
                          f"повтор {attempt}/3")
                    time.sleep(2 ** attempt)
                    continue
                print(f"[tg] {method}: ошибка API: {desc}")
                return False
            return True
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                print(f"[tg] {method}: сбой сети ({e}), повтор {attempt}/3")
                time.sleep(2 ** attempt)
                continue
            print(f"[tg] {method}: сбой (сеть/API): {e}")
            return False
    return False


def send_message(text: str) -> bool:
    """Обычное текстовое сообщение в канал (превью ссылки включено)."""
    return _call("sendMessage", {
        "chat_id": _env("TG_CHAT_ID"),
        "text": text,
    })


def send_photo(photo_url: str, caption: str = "") -> bool:
    """Картинка по URL с подписью (если влезает в лимит 1024)."""
    params = {"chat_id": _env("TG_CHAT_ID"), "photo": photo_url}
    if caption:
        params["caption"] = caption[:CAPTION_LIMIT]
    return _call("sendPhoto", params)


def send_post(text: str, image_url: str = "") -> bool:
    """Дубль поста в канал. Стратегия:
    — есть картинка и текст влезает в подпись → sendPhoto(caption);
    — есть картинка, текст длинный → фото + полный текст отдельным сообщением;
    — картинки нет → sendMessage.
    True — пост дошёл хотя бы одним из способов."""
    if not configured():
        print("[tg] TG_TOKEN или TG_CHAT_ID не заданы — дубль не отправлен.")
        return False
    if image_url and len(text) <= CAPTION_LIMIT:
        if send_photo(image_url, caption=text):
            print("[tg] пост отправлен в Telegram (фото + подпись)")
            return True
        print("[tg] sendPhoto не удался — пробую текстом")
    if image_url:
        ok_photo = send_photo(image_url)
        ok_text = send_message(text)
        if ok_photo or ok_text:
            print("[tg] пост отправлен в Telegram (фото и/или текст)")
            return True
        return False
    if send_message(text):
        print("[tg] пост отправлен в Telegram (текст)")
        return True
    return False


if __name__ == "__main__":
    text = " ".join(sys.argv[1:]).strip() or "тест поста в Telegram"
    if not configured():
        print("[tg] TG_TOKEN или TG_CHAT_ID не заданы — тест не отправлен.")
        print("Задайте переменные окружения, например (PowerShell):")
        print('  $env:TG_TOKEN = "123456789:AA..."')
        print('  $env:TG_CHAT_ID = "@my_channel"')
    else:
        send_post(text)