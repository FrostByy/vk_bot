#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VK Giveaways Bot v3 — публикует бесплатные игры (раздачи) в сообщество ВК.
Источники: RSS/Atom-лента LootScraper (Epic, GOG, Steam, Amazon Prime, Humble,
Epic Mobile, App Store, Google Play) + русскоязычная лента VGTimes.

Новое в v3: к постам прикрепляется картинка. Загрузка фото выполняется
пользовательским токеном (VK_TOKEN_USER) — токен сообщества загрузку фото
не допускает (ошибка 27 в VK API). Если VK_TOKEN_USER не задан, бот
публикует посты текстом со ссылкой, как раньше.

Запуск: python vk_giveaways_bot.py [--dry-run]
На GitHub Actions запускается по расписанию (см. vk_giveaways.yml).

Переменные окружения:
  VK_TOKEN       — ключ доступа сообщества (используется для wall.post)
  VK_GROUP_ID    — числовой ID сообщества (например, 123456789)
  VK_TOKEN_USER  — (необязательно) пользовательский токен Standalone-приложения
                   с правами photos, wall, offline — нужен только для картинок
"""

import os
import re
import sys
import json
import time
import html
import urllib.request
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

# ============================ НАСТРОЙКИ ============================

VK_API_VERSION = "5.199"
UA = "Mozilla/5.0 (VK Giveaways Bot)"

FEEDS = [
    ("LootScraper", "https://feed.eikowagenknecht.com/lootscraper.xml"),
    ("Халява (RU)", "https://vgtimes.ru/rss.xml"),
]
# Если какая-то лента отдаёт 404 — возьмите точную ссылку со страницы
# https://feed.eikowagenknecht.com/ и замените её в списке выше.

MAX_POSTS_PER_RUN = 5       # максимум постов за один запуск
POST_DELAY_SECONDS = 0      # пауза между постами (например, 300 = 5 минут)
ONLY_FRESH_DAYS = 14        # игнорировать записи старше N дней (в т.ч. при первом запуске)
SEEN_FILE = "seen.json"     # база уже опубликованных записей

# Слова в заголовке/описании, при которых пост пропускается (lowercase)
BLOCK_WORDS = []            # пример: ["beta", "playtest"]

# Для общих новостных лент: пост публикуется, только если в заголовке
# есть одно из этих слов (иначе пойдут и обычные новости, а не раздачи).
RUBRIC_FILTERS = {
    "Халява (RU)": ["халява", "бесплатн", "раздач"],
}

EMOJI = {
    "Epic Games Store": "\U0001F381",
    "Epic Mobile (Android)": "\U0001F4F1",
    "Epic Mobile (iOS)": "\U0001F4F1",
    "GOG": "\U0001F381",
    "Steam": "\U0001F381",
    "Amazon Prime Gaming": "\U0001F5C4",
    "Humble": "\U0001F381",
    "App Store": "\U0001F4F1",
    "Google Play": "\U0001F4F1",
    "LootScraper": "\U0001F381",
    "Халява (RU)": "\U0001F381",
}

# ============================ HTTP ============================

def http_get(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

# ============================ RSS / Atom ============================

def _local(tag: str) -> str:
    """Имя тега без пространства имён — работает и для RSS, и для Atom."""
    return tag.rsplit("}", 1)[-1].lower()

def _child(el, name: str):
    for c in el:
        if _local(c.tag) == name:
            return c
    return None

def _text(el, name: str) -> str:
    c = _child(el, name)
    return (c.text or "").strip() if c is not None else ""

def parse_feed(xml_bytes: bytes):
    """Читает RSS 2.0 (item) и Atom (entry). Возвращает список словарей:
    title, link, summary, published, image."""
    root = ET.fromstring(xml_bytes)
    entries = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    items = []
    for e in entries:
        title = html.unescape(_text(e, "title"))

        link = ""
        for c in e:
            if _local(c.tag) != "link":
                continue
            href = c.get("href")
            if href:
                if (c.get("rel") or "alternate") == "alternate" or not link:
                    link = href
            elif c.text and c.text.strip():
                link = c.text.strip()

        desc = _text(e, "description") or _text(e, "summary") or _text(e, "content")

        pub_raw = _text(e, "pubDate") or _text(e, "published") or _text(e, "updated")
        published = None
        if pub_raw:
            try:
                published = parsedate_to_datetime(pub_raw)
            except Exception:
                try:
                    published = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                except Exception:
                    pass

        image = None
        for c in e.iter():
            name = _local(c.tag)
            if name in ("enclosure", "content") and c.get("url"):
                image = c.get("url")
                break
            if name == "link" and c.get("rel") == "enclosure" and c.get("href"):
                image = c.get("href")
                break
        if not image:
            m = re.search(r'<img[^>]+src=["\']([^"\']+)', desc or "", re.I)
            if m:
                image = m.group(1)

        summary = html.unescape(re.sub(r"<[^>]+>", " ", desc or "")).strip()
        summary = re.sub(r"\s+", " ", summary)[:400]

        items.append({
            "title": title,
            "link": link,
            "summary": summary,
            "published": published,
            "image": image,
        })
    return items

def fetch_feed(url: str):
    try:
        items = parse_feed(http_get(url))
        print(f"[ok] лента: {url} — записей: {len(items)}")
        return items
    except Exception as e:
        print(f"[warn] лента недоступна: {url} — {e}")
        return []

# ============================ Картинки ============================

OG_RE = re.compile(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', re.I)

def fetch_og_image(page_url: str):
    """Достаёт картинку-обложку из HTML-страницы раздачи."""
    try:
        text = http_get(page_url).decode("utf-8", "ignore")
        m = OG_RE.search(text)
        if m:
            return m.group(1)
    except Exception as e:
        print(f"[warn] og:image недоступен: {e}")
    return None

def _is_vk_image(data: bytes) -> bool:
    """ВК принимает JPEG, PNG и GIF. WebP и прочее отбраковываем сразу."""
    if len(data) > 20 * 1024 * 1024 or len(data) < 1024:
        return False
    return (data[:3] == b"\xff\xd8\xff"
            or data[:8] == b"\x89PNG\r\n\x1a\n"
            or data[:6] in (b"GIF87a", b"GIF89a"))

def vk_api(method: str, token: str, **params):
    """Вызов метода VK API. Возвращает поле response или бросает исключение."""
    params["access_token"] = token
    params["v"] = VK_API_VERSION
    req = urllib.request.Request(
        "https://api.vk.com/method/" + method,
        data=urllib.parse.urlencode(params).encode(),
        headers={"User-Agent": UA},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read())
    if "error" in resp:
        raise RuntimeError(resp["error"].get("error_msg", str(resp["error"])))
    return resp["response"]

def upload_photo_to_vk(user_token: str, group_id: str, image_url: str):
    """Скачивает картинку и загружает её на стену сообщества.

    Требует пользовательский токен (права photos): ключ сообщества загрузку
    фото не проходит — ошибка 27 VK API. Возвращает 'photo_OWNER_ID'."""
    try:
        data = http_get(image_url, timeout=40)
    except Exception as e:
        print(f"[warn] картинка не скачалась: {e}")
        return None
    if not _is_vk_image(data):
        print("[warn] картинка не в формате JPEG/PNG/GIF — пропускаю")
        return None
    try:
        server_url = vk_api("photos.getWallUploadServer", user_token, group_id=int(group_id))["upload_url"]
        boundary = "----vkbotboundary"
        name = "cover.jpg" if data[:3] == b"\xff\xd8\xff" else (
            "cover.png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "cover.gif")
        body = (f"--{boundary}\r\nContent-Disposition: form-data; "
                f'name="photo"; filename="{name}"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + \
               f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            server_url, data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                     "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            saved = json.loads(r.read())
        ph = vk_api("photos.saveWallPhoto", user_token,
                    group_id=int(group_id),
                    server=saved["server"], photo=saved["photo"], hash=saved["hash"])[0]
        result = f'photo{ph["owner_id"]}_{ph["id"]}'
        print("[ok] картинка загружена в ВК")
        return result
    except Exception as e:
        print(f"[warn] загрузка фото в ВК не удалась: {e}")
        return None

# ============================ Пост ============================

def build_post(rubric: str, item: dict) -> str:
    e = EMOJI.get(rubric, "\U0001F381")
    parts = [f'{e} РАЗДАЧА | {rubric}', "", f"\u25B8 {item['title']}", ""]
    if item["summary"]:
        parts += [item["summary"][:300], ""]
    parts.append(item["link"])
    parts.append("")
    parts.append("#\u0440\u0430\u0437\u0434\u0430\u0447\u0430 #\u0445\u0430\u043b\u044f\u0432\u0430")
    return "\n".join(parts)

def vk_post(token: str, group_id: str, message: str, attachment):
    params = {
        "owner_id": -int(group_id),
        "from_group": 1,
        "message": message,
    }
    if attachment:
        params["attachments"] = attachment
    resp = vk_api("wall.post", token, **params)
    return resp["post_id"]

# ============================ Дедупликация ============================

def load_seen() -> set:
    if os.path.exists(SEEN_FILE):
        try:
            with open(SEEN_FILE, encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            pass
    return set()

def save_seen(seen: set):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False)

def item_key(item: dict) -> str:
    return item.get("link") or item.get("title", "")

# ============================ main ============================

def main():
    dry_run = "--dry-run" in sys.argv
    token = os.environ.get("VK_TOKEN", "")
    group_id = os.environ.get("VK_GROUP_ID", "")
    user_token = os.environ.get("VK_TOKEN_USER", "")
    if not dry_run and (not token or not group_id):
        print("[err] нужны переменные окружения VK_TOKEN и VK_GROUP_ID")
        sys.exit(1)

    if user_token:
        print("[ok] VK_TOKEN_USER задан — посты пойдут с картинками")
    else:
        print("[warn] VK_TOKEN_USER не задан — публикуем без картинок")

    seen = load_seen()
    cutoff = datetime.now(timezone.utc) - timedelta(days=ONLY_FRESH_DAYS)
    candidates = []
    for rubric, url in FEEDS:
        for it in fetch_feed(url):
            key = item_key(it)
            if not key or key in seen:
                continue
            pub = it.get("published")
            if pub is not None:
                if pub.tzinfo is None:
                    pub = pub.replace(tzinfo=timezone.utc)
                if pub < cutoff:
                    continue
            if any(w in (it["title"] + it["summary"]).lower() for w in BLOCK_WORDS):
                continue
            need = RUBRIC_FILTERS.get(rubric)
            if need and not any(w in it["title"].lower() for w in need):
                continue
            candidates.append((rubric, it))
    # свежие — первыми
    candidates.sort(key=lambda x: x[1].get("published") or datetime(1970, 1, 1, tzinfo=timezone.utc),
                    reverse=True)

    if not candidates:
        print("[ok] новых раздач нет")
        return

    for rubric, it in candidates[:MAX_POSTS_PER_RUN]:
        text = build_post(rubric, it)
        if dry_run:
            img = it.get("image") or ""
            print("=" * 60)
            print(f"[RUBRIC] {rubric}")
            print(text)
            print(f"[IMG] {img if img else '(не найдена — попробуем og:image)'}")
            continue
        attachment = None
        if user_token:
            img_url = it.get("image")
            if img_url:
                attachment = upload_photo_to_vk(user_token, group_id, img_url)
            if not attachment and it.get("link"):
                og = fetch_og_image(it["link"])
                if og:
                    attachment = upload_photo_to_vk(user_token, group_id, og)
            if not attachment:
                print("[warn] картинка не найдена, публикуем без неё")
        try:
            pid = vk_post(token, group_id, text, attachment)
            print(f"[ok] пост #{pid} опубликован: {it['title'][:60]}")
            seen.add(item_key(it))
            save_seen(seen)
        except Exception as e:
            print(f"[err] пост не опубликован: {e}")
        if POST_DELAY_SECONDS:
            time.sleep(POST_DELAY_SECONDS)

if __name__ == "__main__":
    main()
