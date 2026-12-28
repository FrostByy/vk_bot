#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""notify_tg.py — дубль постов бота в Telegram-канал (с кнопками и опросами).

v5.18.1:
- TG_CHAT_ID может быть список через запятую (несколько каналов)
- TG_THREAD_ID — топик для супергрупп (message_thread_id)
- send_post() принимает button_url («🎮 Забрать игру») и when (дата отложки)
- caption-оверфлоу: если подпись > 1024 — фото+подпись, остаток reply-сообщением
- send_message() поддерживает disable_web_page_preview и reply_to_message_id
- send_media_group_urls() — альбом из 2–10 фото по URL (для сборок раздач)
- send_alert(silent=True) — без звука для info-алертов
- send_digest() — дайджест (текст, без превью)
"""

import os
import json
import time
import uuid
import urllib.request
import urllib.error
import urllib.parse

TG_API_URL = "https://api.telegram.org/bot{token}/{method}"
CAPTION_LIMIT = 1024
TEXT_LIMIT = 4096


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _chat_ids() -> list:
    raw = _env("TG_CHAT_ID")
    return [c.strip() for c in raw.split(",") if c.strip()]


def _thread_id():
    t = _env("TG_THREAD_ID")
    return int(t) if t and t.isdigit() else None


def configured() -> bool:
    return bool(_env("TG_TOKEN") and _chat_ids())


def _call(method: str, chat_id: str, params: dict):
    """POST к Telegram Bot API.

    Возвращает:
      - int > 0 — message_id (успех)
      - 0       — успех без message_id (sendMediaGroup: массив, берём [0])
      - None    — ошибка
    """
    p = dict(params)
    p["chat_id"] = chat_id
    if "parse_mode" not in p:
        p["parse_mode"] = "HTML"
    tid = _thread_id()
    if tid and "message_thread_id" not in p:
        p["message_thread_id"] = tid

    for attempt in range(1, 4):
        req = urllib.request.Request(
            TG_API_URL.format(token=_env("TG_TOKEN"), method=method),
            data=urllib.parse.urlencode(p).encode(),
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
                return None
            result = resp.get("result")
            if isinstance(result, list) and result:
                return result[0].get("message_id") or 0
            if isinstance(result, dict):
                return result.get("message_id") or 0
            return 0
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            print(f"[tg] {method}: сбой (сеть/API): {e}")
            return None
    return None


def _send_to_all(method: str, params: dict, silent: bool = False) -> bool:
    """Шлёт во все чаты из TG_CHAT_ID. True — все доставлены."""
    chat_ids = _chat_ids()
    if not chat_ids:
        return False
    all_ok = True
    for cid in chat_ids:
        p = dict(params)
        if silent:
            p["disable_notification"] = True
        if _call(method, cid, p) is None:
            all_ok = False
    return all_ok


def _split_caption(text: str, limit: int = CAPTION_LIMIT):
    """Режет длинный текст на caption + остаток (остаток пойдёт reply)."""
    if len(text) <= limit:
        return text, ""
    cut = text[:limit]
    nl = cut.rfind("\n")
    if nl > limit * 0.7:
        return cut[:nl].rstrip(), text[nl:].lstrip("\n")
    sp = cut.rfind(" ")
    if sp > limit * 0.7:
        return cut[:sp].rstrip(), text[sp + 1:].lstrip()
    return cut, text[limit:]


def _split_text(text: str, limit: int = TEXT_LIMIT) -> list:
    if len(text) <= limit:
        return [text]
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > limit and cur:
            chunks.append(cur.rstrip())
            cur = line + "\n"
        else:
            cur += line + "\n"
    if cur.strip():
        chunks.append(cur.rstrip())
    return chunks


def _merge_markup(reply_markup: str, buy_url: str = "") -> str:
    """Объединяет существующий inline_keyboard с кнопкой «🎮 Забрать игру»."""
    keyboard = None
    if reply_markup:
        try:
            kb = json.loads(reply_markup) if isinstance(reply_markup, str) else reply_markup
            keyboard = kb.get("inline_keyboard") or []
        except Exception:
            keyboard = None
    if buy_url:
        if keyboard is None:
            keyboard = []
        # пробуем влепить рядом с трейлером (если в ряду < 2 кнопок)
        if keyboard and len(keyboard[0]) < 2:
            keyboard[0].append({"text": "🎮 Забрать игру", "url": buy_url})
        else:
            keyboard.append([{"text": "🎮 Забрать игру", "url": buy_url}])
    if keyboard:
        return json.dumps({"inline_keyboard": keyboard})
    return ""


def _upload_photo_single(image_bytes: bytes, caption: str, reply_markup: str,
                         chat_id: str, silent: bool = False):
    """Одна загрузка sendPhoto (multipart) в один чат. Возвращает message_id | None."""
    boundary = "----WebKitFormBoundary" + uuid.uuid4().hex
    parts = []

    def field(name, value):
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )

    field("chat_id", chat_id)
    field("parse_mode", "HTML")
    if caption:
        field("caption", caption[:CAPTION_LIMIT])
    if reply_markup:
        field("reply_markup", reply_markup)
    if silent:
        field("disable_notification", "true")
    tid = _thread_id()
    if tid:
        field("message_thread_id", str(tid))

    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="photo"; filename="cover.jpg"\r\n'
        f"Content-Type: image/jpeg\r\n\r\n".encode()
    )
    parts.append(image_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    data = b"".join(parts)

    req = urllib.request.Request(
        TG_API_URL.format(token=_env("TG_TOKEN"), method="sendPhoto"),
        data=data,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read())
        if not resp.get("ok"):
            print(f"[tg] sendPhoto: ошибка API: {resp.get('description')}")
            return None
        result = resp.get("result") or {}
        return result.get("message_id") or 0
    except Exception as e:
        print(f"[tg] sendPhoto (файл): сбой {e}")
        return None


def _upload_photo_bytes(image_bytes: bytes, caption: str, reply_markup: str = "",
                        silent: bool = False):
    """Шлёт фото во все чаты. Возвращает message_id первого чата | None."""
    chat_ids = _chat_ids()
    if not chat_ids:
        return None
    first_mid = None
    for i, cid in enumerate(chat_ids):
        mid = _upload_photo_single(image_bytes, caption, reply_markup, cid, silent)
        if mid is None:
            continue
        if i == 0:
            first_mid = mid
    return first_mid


def _send_photo_url(image_url: str, caption: str, reply_markup: str = "",
                    silent: bool = False):
    """sendPhoto по URL. Возвращает message_id | None."""
    params = {"photo": image_url, "caption": caption[:CAPTION_LIMIT]}
    if reply_markup:
        params["reply_markup"] = reply_markup
    first_mid = None
    for i, cid in enumerate(_chat_ids()):
        p = dict(params)
        if silent:
            p["disable_notification"] = True
        mid = _call("sendPhoto", cid, p)
        if mid is None:
            continue
        if i == 0:
            first_mid = mid
    return first_mid


def _send_media_group_urls(urls: list, caption: str = "", reply_markup: str = "",
                           silent: bool = False) -> bool:
    """Альбом из 2–10 фото по URL. Telegram сам скачает картинки."""
    urls = [u for u in (urls or []) if u]
    if len(urls) < 2:
        return False
    urls = urls[:10]
    media = []
    for i, u in enumerate(urls):
        m = {"type": "photo", "media": u}
        if i == 0 and caption:
            m["caption"] = caption[:CAPTION_LIMIT]
            m["parse_mode"] = "HTML"
        media.append(m)
    params = {"media": json.dumps(media)}
    if reply_markup:
        params["reply_markup"] = reply_markup
    if silent:
        params["disable_notification"] = "true"
    return _send_to_all("sendMediaGroup", params)


def send_alert(text: str, silent: bool = False) -> bool:
    """Алерт админу. Если TG_ADMIN_ID задан — шлём туда, иначе в TG_CHAT_ID(ы)."""
    if not _env("TG_TOKEN"):
        return False
    admin_id = _env("TG_ADMIN_ID")
    chat_id = admin_id or (_chat_ids()[0] if _chat_ids() else "")
    if not chat_id:
        return False
    print("[tg] отправка алерта...")
    params = {"text": text[:4000], "disable_web_page_preview": True}
    if silent:
        params["disable_notification"] = True
    return _call("sendMessage", chat_id, params) is not None


def send_poll(question: str, options: list) -> bool:
    """Опрос во все каналы из TG_CHAT_ID."""
    if not configured():
        return False
    params = {
        "question": question,
        "options": json.dumps(options),
        "is_anonymous": True,
    }
    return _send_to_all("sendPoll", params)


def send_message(text: str, reply_markup: str = "", disable_preview: bool = True,
                 reply_to: int = None, silent: bool = False) -> bool:
    """Текстовое сообщение (с разбивкой >4096)."""
    chat_ids = _chat_ids()
    if not chat_ids:
        return False
    chunks = _split_text(text)
    single_chat = len(chat_ids) == 1
    prev_mid = None
    for i, chunk in enumerate(chunks):
        params = {"text": chunk, "disable_web_page_preview": disable_preview}
        if i == 0 and reply_markup:
            params["reply_markup"] = reply_markup
        if single_chat and reply_to and i == 0:
            params["reply_to_message_id"] = reply_to
        elif single_chat and prev_mid:
            params["reply_to_message_id"] = prev_mid
        ok = _send_to_all("sendMessage", params, silent=silent)
        if not ok:
            return False
        prev_mid = None  # multi-chat: reply_to не работает, сбрасываем
    return True


def send_digest(text: str, silent: bool = False) -> bool:
    """Дайджест (текст, без превью ссылок)."""
    return send_message(text, disable_preview=True, silent=silent)


def _send_reply_chunks(rest: str, reply_to_id: int, silent: bool = False):
    """Досылка остатка текста reply-сообщениями к caption."""
    if not rest:
        return
    chunks = _split_text(rest)
    single_chat = len(_chat_ids()) == 1
    prev = reply_to_id
    for chunk in chunks:
        params = {"text": chunk, "disable_web_page_preview": True}
        if single_chat and prev:
            params["reply_to_message_id"] = prev
        ok = _send_to_all("sendMessage", params, silent=silent)
        prev = None
        if not ok:
            return


def send_post(text: str, image_bytes: bytes = None, image_url: str = "",
              reply_markup: str = "", button_url: str = "", when=None,
              disable_preview: bool = True, silent: bool = False,
              images_urls: list = None) -> bool:
    """Пост в Telegram.

    - images_urls (list, 2+) → альбом (media group), остальное игнорируется
    - image_bytes → sendPhoto (файл)
    - image_url   → sendPhoto (URL)
    - иначе       → sendMessage

    Если подпись > 1024 — фото+подпись, остаток reply-сообщением.
    button_url добавляет кнопку «🎮 Забрать игру» (рядом с трейлером).
    when (datetime) — добавляет «📅 Запланировано на ...» к тексту.
    """
    if not configured():
        return False

    final_markup = _merge_markup(reply_markup, button_url)

    if when is not None:
        try:
            text = text + f"\n\n📅 Запланировано на {when.strftime('%d.%m %H:%M')} МСК"
        except Exception:
            pass

    # 1) Альбом
    urls = [u for u in (images_urls or []) if u]
    if len(urls) >= 2:
        caption, rest = _split_caption(text)
        if _send_media_group_urls(urls, caption, final_markup, silent=silent):
            print("[tg] пост отправлен (альбом)")
            if rest:
                _send_reply_chunks(rest, 0, silent=silent)
            return True
        print("[tg] альбом не удался — пробую одиночное фото/текст")

    # 2) Файл
    if image_bytes:
        caption, rest = _split_caption(text)
        mid = _upload_photo_bytes(image_bytes, caption, final_markup, silent=silent)
        if mid:
            print(f"[tg] пост отправлен (файл{', + продолжение' if rest else ''})")
            if rest:
                _send_reply_chunks(rest, mid, silent=silent)
            return True
        print("[tg] sendPhoto (файл) не удался — пробую URL/текст")

    # 3) URL
    if image_url:
        caption, rest = _split_caption(text)
        mid = _send_photo_url(image_url, caption, final_markup, silent=silent)
        if mid:
            print(f"[tg] пост отправлен (URL{', + продолжение' if rest else ''})")
            if rest:
                _send_reply_chunks(rest, mid, silent=silent)
            return True
        print("[tg] sendPhoto (URL) не удался — пробую текст")

    # 4) Текст
    ok = send_message(text, reply_markup=final_markup,
                      disable_preview=disable_preview, silent=silent)
    if ok:
        print("[tg] пост отправлен (текст)")
    return ok