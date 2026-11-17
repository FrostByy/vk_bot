#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
notify_tg.py — дубль постов бота в Telegram-канал (v5.11) и алерты (v5.13.10).

Требует переменные окружения (в Actions — из GitHub Secrets):
  TG_TOKEN      — токен бота от @BotFather
  TG_CHAT_ID    — @имя_канала (публичный) или числовой ID (приватный)
  TG_ADMIN_ID   — (опционально) ID админа для технических алертов.
                  Если не задан, алерты уйдут в TG_CHAT_ID.

v5.13.10: добавлена функция send_alert() для отправки технических ошибок.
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


def _call(method: str, chat_id: str, params: dict) -> bool:
    """POST к Telegram Bot API. True — метод отработал без ошибки."""
    params["chat_id"] = chat_id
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
                    wait = resp.get("parameters", {}).get("retry_after", 2 ** attempt)
                    time.sleep(wait)
                    continue
                if err_code in (500, 502, 503, 504) and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                print(f"[tg] {method}: ошибка API: {desc}")
                return False
            return True
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            print(f"[tg] {method}: сбой (сеть/API): {e}")
            return False
    return False


def send_alert(text: str) -> bool:
    """Отправляет технический алерт (ошибка, падение).
    Идет в TG_ADMIN_ID, если задан. Иначе в TG_CHAT_ID."""
    if not _env("TG_TOKEN"):
        return False
    admin_id = _env("TG_ADMIN_ID") or _env("TG_CHAT_ID")
    if not admin_id:
        return False
    print(f"[tg] отправка алерта...")
    return _call("sendMessage", admin_id, {"text": text[:4000]})


def send_message(text: str) -> bool:
    return _call("sendMessage", _env("TG_CHAT_ID"), {"text": text})


def send_photo(photo_url: str, caption: str = "") -> bool:
    params = {"photo": photo_url}
    if caption:
        params["caption"] = caption[:CAPTION_LIMIT]
    return _call("sendPhoto", _env("TG_CHAT_ID"), params)


def send_post(text: str, image_url: str = "") -> bool:
    if not configured():
        print("[tg] TG_TOKEN или TG_CHAT_ID не заданы — дубль не отправлен.")
        return False
    if image_url and len(text) <= CAPTION_LIMIT:
        if send_photo(image_url, caption=text):
            print("[tg] пост отправлен в Telegram (фото + подпись)")
            return True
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
        print("[tg] TG_TOKEN или TG_CHAT_ID не заданы")
    else:
        send_post(text)