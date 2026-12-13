#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""notify_tg.py — дубль постов бота в Telegram-канал (с кнопками и опросами)."""

import os
import sys
import json
import time
import uuid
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
    params["parse_mode"] = "HTML"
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

def _upload_photo_bytes(image_bytes: bytes, caption: str, reply_markup: str = "") -> bool:
    """Отправляет локальный файл в Telegram (multipart/form-data)."""
    boundary = "----WebKitFormBoundary" + uuid.uuid4().hex
    body = []
    body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{_env('TG_CHAT_ID')}\r\n".encode())
    body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"parse_mode\"\r\n\r\nHTML\r\n".encode())
    if caption:
        body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption[:CAPTION_LIMIT]}\r\n".encode())
    if reply_markup:
        body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"reply_markup\"\r\n\r\n{reply_markup}\r\n".encode())
    
    body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"cover.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".encode())
    body.append(image_bytes)
    body.append(f"\r\n--{boundary}--\r\n".encode())
    
    data = b"".join(body)
    req = urllib.request.Request(
        TG_API_URL.format(token=_env("TG_TOKEN"), method="sendPhoto"),
        data=data,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read())
        if not resp.get("ok"):
            print(f"[tg] sendPhoto: ошибка API: {resp.get('description')}")
            return False
        return True
    except Exception as e:
        print(f"[tg] sendPhoto (файл): сбой {e}")
        return False

def send_alert(text: str) -> bool:
    if not _env("TG_TOKEN"): return False
    admin_id = _env("TG_ADMIN_ID") or _env("TG_CHAT_ID")
    if not admin_id: return False
    print(f"[tg] отправка алерта...")
    return _call("sendMessage", admin_id, {"text": text[:4000]})

def send_poll(question: str, options: list) -> bool:
    """Отправляет опрос в канал."""
    if not configured(): return False
    params = {
        "question": question,
        "options": json.dumps(options),
        "is_anonymous": True
    }
    return _call("sendPoll", _env("TG_CHAT_ID"), params)

def send_message(text: str, reply_markup: str = "") -> bool:
    params = {"text": text}
    if reply_markup:
        params["reply_markup"] = reply_markup
    return _call("sendMessage", _env("TG_CHAT_ID"), params)

def send_post(text: str, image_bytes: bytes = None, image_url: str = "", reply_markup: str = "") -> bool:
    if not configured(): return False
    if image_bytes:
        if _upload_photo_bytes(image_bytes, caption=text, reply_markup=reply_markup):
            print("[tg] пост отправлен в Telegram (файл + подпись)")
            return True
        print("[tg] sendPhoto (файл) не удался — пробую текстом")
        
    if image_url and len(text) <= CAPTION_LIMIT:
        params = {"photo": image_url, "caption": text}
        if reply_markup:
            params["reply_markup"] = reply_markup
        if _call("sendPhoto", _env("TG_CHAT_ID"), params):
            print("[tg] пост отправлен в Telegram (URL + подпись)")
            return True
            
    if send_message(text, reply_markup):
        print("[tg] пост отправлен в Telegram (текст)")
        return True
    return False