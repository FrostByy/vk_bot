#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VK Giveaways Bot v3.2 — публикует бесплатные игры (раздачи) в сообщество ВК.
Источники: RSS/Atom-лента LootScraper (Epic, GOG, Steam, Amazon Prime, Humble,
Epic Mobile, App Store, Google Play) + русскоязычная лента VGTimes.

Новое в v3.2: с конца сентября 2025 ВК требует перед публикацией ссылки
вызывать wall.parseAttachedLink — иначе wall.post со ссылкой падает с
ошибкой link_photo_sizing_rule. Бот теперь: 1) парсит ссылку, 2) публикует
со сниппетом, 3) если ВК отказал — публикует текстом со ссылкой в тексте.

Запуск: python vk_giveaways_bot.py [--dry-run]
На GitHub Actions запускается по расписанию (см. vk_giveaways.yml).

Переменные окружения:
  VK_TOKEN       — ключ доступа сообщества (используется для wall.post)
  VK_GROUP_ID    — числовой ID сообщества (например, 123456789)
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
    title, link, summary, published."""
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

        summary = html.unescape(re.sub(r"<[^>]+>", " ", desc or "")).strip()
        summary = re.sub(r"\s+", " ", summary)[:400]

        items.append({
            "title": title,
            "link": link,
            "summary": summary,
            "published": published,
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

# ============================ VK API ============================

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

_ID_RE = re.compile(r"^-?\d+_\d+$")

def parse_attached_link(token: str, url: str) -> dict:
    """С конца сентября 2025 ВК требует прогонять ссылку через
    wall.parseAttachedLink перед wall.post. Метод достаёт со страницы
    заголовок и картинку для сниппета. Возвращает {'photo_id': ..., 'title': ...}."""
    out = {}
    try:
        resp = vk_api("wall.parseAttachedLink", token, links=json.dumps([url]))
        data = (resp or {}).get("data") or []
        if not data:
            return out
        el = data[0]

        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if k in ("photo", "photo_id") and isinstance(v, str) and _ID_RE.match(v):
                        out.setdefault("photo_id", v)
                    if k == "photo" and isinstance(v, dict):
                        oid = v.get("owner_id") or v.get("id")
                        pid = v.get("id")
                        if oid is not None and pid is not None:
                            out.setdefault("photo_id", f"{oid}_{pid}")
                    if k == "title" and isinstance(v, str) and v.strip():
                        out.setdefault("title", v.strip())
                    walk(v)
            elif isinstance(x, list):
                for i in x:
                    walk(i)

        walk(el)
        if out.get("photo_id"):
            print(f"[ok] parseAttachedLink: сниппет с картинкой {out['photo_id']}")
        else:
            print("[warn] parseAttachedLink: картинки на странице не нашёл")
    except Exception as e:
        print(f"[warn] parseAttachedLink не сработал: {e}")
    return out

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

def vk_post(token: str, group_id: str, message: str, link: str = "",
            link_photo_id: str = "", link_title: str = ""):
    params = {
        "owner_id": -int(group_id),
        "from_group": 1,
        "message": message,
    }
    if link:
        params["attachments"] = link
    if link_photo_id:
        params["link_photo_id"] = link_photo_id
    if link_title:
        params["link_title"] = link_title[:100]
    resp = vk_api("wall.post", token, **params)
    return resp["post_id"]

def publish(token: str, group_id: str, text: str, link: str):
    """Публикует пост со сниппетом; если ВК отказал — повторяет без вложения."""
    if link:
        parsed = parse_attached_link(token, link)
        try:
            return vk_post(token, group_id, text, link,
                           parsed.get("photo_id", ""), parsed.get("title", ""))
        except Exception as e:
            if "link_photo_sizing_rule" in str(e) or "No photo given" in str(e):
                print("[warn] ВК не дал сниппет — публикую текстом со ссылкой")
            else:
                raise
    return vk_post(token, group_id, text, "")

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
        link = it.get("link", "")
        if dry_run:
            print("=" * 60)
            print(f"[RUBRIC] {rubric}")
            print(text)
            print(f"[ATTACH] {link if link else '(ссылки нет — пост без превью)'}")
            continue
        try:
            pid = publish(token, group_id, text, link)
            print(f"[ok] пост #{pid} опубликован: {it['title'][:60]}")
            seen.add(item_key(it))
            save_seen(seen)
        except Exception as e:
            print(f"[err] пост не опубликован: {e}")
        if POST_DELAY_SECONDS:
            time.sleep(POST_DELAY_SECONDS)

if __name__ == "__main__":
    main()
