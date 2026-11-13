#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
notify_tg.py — отправка постов бота в Telegram-канал (дубль постов ВК).

Подключение в боте (в vk_giveaways_bot.py, внутри блока успеха публикации):

    import notify_tg
    notify_tg.send_post(text, image_url=img_url)

Требует переменные окружения (в Actions берутся из GitHub Secrets):
  TG_TOKEN    — токен бота от @BotFather (формат 123456:AA...)
  TG_CHAT_ID  — адрес канала: @username публичного канала или числовой
                ID вида -100XXXXXXXXXX (узнать можно у @userinfobot:
                переслать туда любое сообщение из канала)

ВАЖНО: бот должен быть добавлен в канал как администратор с правом
"Публикация сообщений" — иначе Telegram вернёт "not enough rights".

Локальная проверка (PowerShell):
  $env:TG_TOKEN = "токен_бота"
  $env:TG_CHAT_ID = "@ваш_канал"
  python notify_tg.py "тест поста в Telegram"

Дизайн: сбой Telegram НИКОГДА не роняет основную публикацию в ВК —
все ошибки глотаются с печатью в лог [tg].
"""

import os
import json
import urllib.request
import urllib.parse

TG_API = "https://api.telegram.org/bot{token}/{method}"


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def configured() -> bool:
    return bool(_env("TG_TOKEN") and _env("TG_CHAT_ID"))


def _call(method: str, **params):
    token = _env("TG_TOKEN")
    req = urllib.request.Request(
        TG_API.format(token=token, method=method),
        data=urllib.parse.urlencode(params).encode(),
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read())
    if not resp.get("ok"):
        raise RuntimeError(resp.get("description", "неизвестная ошибка Telegram"))
    return resp.get("result")


def send_post(text: str, image_url: str = "") -> bool:
    """Отправляет пост в канал. Если есть картинка — sendPhoto с подписью
    (Telegram сам скачает картинку по URL), иначе sendMessage.
    Подпись у sendPhoto ограничена 1024 символами: длинный текст шлём
    двумя сообщениями (картинка отдельно + текст отдельно).
    Возвращает True/False. Исключений не бросает — сбой Telegram не должен
    влиять на публикацию в ВК."""
    if not configured():
        print("[tg] TG_TOKEN/TG_CHAT_ID не заданы — в Telegram не отправляю")
        return False
    chat = _env("TG_CHAT_ID")
    text = text.strip()
    try:
        if image_url and len(text) <= 1024:
            _call("sendPhoto", chat_id=chat, photo=image_url, caption=text)
        elif image_url:
            _call("sendPhoto", chat_id=chat, photo=image_url)
            _call("sendMessage", chat_id=chat, text=text)
        else:
            _call("sendMessage", chat_id=chat, text=text)
        print("[tg] пост отправлен в Telegram")
        return True
    except Exception as e:
        print(f"[tg] в Telegram не отправлено: {e}")
        return False


if __name__ == "__main__":
    import sys
    msg = " ".join(sys.argv[1:]).strip() or "тест поста в Telegram"
    if not configured():
        print("[tg] TG_TOKEN или TG_CHAT_ID не заданы.")
        print("Задайте переменные окружения, например (PowerShell):")
        print('  $env:TG_TOKEN = "токен_бота"')
        print('  $env:TG_CHAT_ID = "@ваш_канал"')
    else:
        send_post(msg)
