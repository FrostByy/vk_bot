#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VK Giveaways Bot v2 — публикует бесплатные игры (раздачи) в сообщество ВК.
Источники: RSS-ленты LootScraper (Epic, GOG, Steam, Amazon Prime, Humble,
Epic Mobile, App Store, Google Play) + русскоязычная лента VGTimes.

Запуск: python vk_giveaways_bot.py [--dry-run]
На GitHub Actions запускается по расписанию (см. vk_giveaways.yml).

Переменные окружения:
  VK_TOKEN     — ключ доступа сообщества (права: Управление сообществом + Фотографии)
  VK_GROUP_ID  — числовой ID сообщества (например, 123456789)
"""

import os
import re
import sys
import json
import time
import html
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

# ============================ НАСТРОЙКИ ============================

FEEDS = [
    # (название рубрики, URL RSS-ленты)
    ("Epic Games Store",  "https://feed.phenx.de/lootscraper_epic_game.xml"),
    ("Epic Mobile (Android)", "https://feed.phenx.de/lootscraper_epic_android.xml"),
    ("Epic Mobile (iOS)",     "https://feed.phenx.de/lootscraper_epic_ios.xml"),
    ("GOG",               "https://feed.phenx.de/lootscraper_gog_game.xml"),
    ("Steam",             "https://feed.phenx.de/lootscraper_steam_game.xml"),
    ("Amazon Prime Gaming", "https://feed.phenx.de/lootscraper_amazon_game.xml"),
    ("Humble",            "https://feed.phenx.de/lootscraper_humble_game.xml"),
    ("App Store",         "https://feed.phenx.de/lootscraper_apple_app.xml"),
    ("Google Play",       "https://feed.phenx.de/lootscraper_google_app.xml"),
    ("Халява (RU)",       "https://vgtimes.ru/free/rss"),
]
# Если какая-то лента отдаёт 404 — возьмите точную ссылку со страницы
# https://feed.eikowagenknecht.com/ и замените её в списке выше.

MAX_POSTS_PER_RUN = 5       # максимум постов за один запуск
POST_DELAY_SECONDS = 0      # пауза между постами (например, 300 = 5 минут)
ONLY_FRESH_DAYS = 14        # игнорировать записи старше N дней (в т.ч. при первом запуске)
SEEN_FILE = "seen.json"     # база уже опубликованных записей

# Слова в заголовке/описании, при которых пост пропускается (lowercase)
BLOCK_WORDS = []            # пример: ["beta", "playtest"]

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
    "Халява (RU)": "\U0001F381",
}

# ============================ HTTP ============================

def http_get(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (VK Giveaways Bot)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

# ============================ RSS ============================

def parse_feed(xml_bytes: bytes):
    """Возвращает список словарей: title, link, summary, published, image."""
    root = ET.fromstring(xml_bytes)
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = item.findtext("description") or ""
        pub = item.findtext("pubDate") or ""
        published = None
        if pub:
            try:
                published = parsedate_to_datetime(pub)
            except Exception:
                pass
        image = None
        enc = item.find("enclosure")
        if enc is not None and enc.get("url"):
            image = enc.get("url")
        if not image:
            for mc in item.iter("{*}content"):
                u = mc.get("url")
                if u:
                    image = u
                    break
        if not image:
            m = re.search(r'<img[^>]+src=["\']([^"\']+)', desc, re.I)
            if m:
                image = m.group(1)
        summary = html.unescape(re.sub(r"<[^>]+>", " ", desc)).strip()
        summary = re.sub(r"\s+", " ", summary)[:400]
        items.append({
            "title": html.unescape(title),
            "link": link,
            "summary": summary,
            "published": published,
            "image": image,
        })
    return items

def fetch_feed(url: str):
    try:
        return parse_feed(http_get(url))
    except Exception as e:
        print(f"[warn] лента недоступна: {url} — {e}")
        return []

# ============================ Картинки ============================

OG_RE = re.compile(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', re.I)

def fetch_og_image(page_url: str):
    try:
        text = http_get(page_url).decode("utf-8", "ignore")
        m = OG_RE.search(text)
        if m:
            return m.group(1)
    except Exception as e:
        print(f"[warn] og:image недоступен: {e}")
    return None

def upload_photo_to_vk(token: str, group_id: str, image_url: str) -> str | None:
    """Скачивает картинку и загружает на стену ВК. Возвращает 'photo_OWNER_ID'."""
    try:
        data = http_get(image_url, timeout=40)
    except Exception as e:
        print(f"[warn] картинка не скачалась: {e}")
        return None
    if len(data) > 20 * 1024 * 1024 or len(data) < 1024:
        return None
    if not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:6] in (b"GIF87a", b"GIF89a")):
        return None
    api = "https://api.vk.com/method/"
    def call(method, **params):
        params["access_token"] = token
        params["v"] = "5.199"
        req = urllib.request.Request(
            api + method,
            data=urllib.parse.urlencode(params).encode(),
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read())
        if "error" in resp:
            raise RuntimeError(resp["error"].get("error_msg", str(resp["error"])))
        return resp["response"]
    try:
        up = call("photos.getWallUploadServer", group_id=int(group_id))
        boundary = "----vkbotboundary"
        name = "cover.jpg" if data[:3] == b"\xff\xd8\xff" else "cover.png"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; "
                f'name="photo"; filename="{name}"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + \
               f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(up["upload_url"], data=body,
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                                              "User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            saved = json.loads(r.read())
        ph = call("photos.saveWallPhoto", group_id=int(group_id),
                  server=saved["server"], photo=saved["photo"], hash=saved["hash"])[0]
        return f'photo{ph["owner_id"]}_{ph["id"]}'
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

def vk_post(token: str, group_id: str, message: str, attachment: str | None) -> int:
    params = {
        "owner_id": -int(group_id),
        "from_group": 1,
        "message": message,
    }
    if attachment:
        params["attachments"] = attachment
    api = "https://api.vk.com/method/"
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(api + "wall.post", data=data,
                                 headers={"User-Agent": "Mozilla/5.0",
                                          "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read())
    if "error" in resp:
        raise RuntimeError(resp["error"].get("error_msg", str(resp["error"])))
    return resp["response"]["post_id"]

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
    if not dry_run and (not token or not group_id):
        print("[err] нужны переменные окружения VK_TOKEN и VK_GROUP_ID")
        sys.exit(1)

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
        img_url = it.get("image")
        if img_url:
            attachment = upload_photo_to_vk(token, group_id, img_url)
        if not attachment and it.get("link"):
            og = fetch_og_image(it["link"])
            if og:
                attachment = upload_photo_to_vk(token, group_id, og)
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
