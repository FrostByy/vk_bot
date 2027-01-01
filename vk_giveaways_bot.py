#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VK Giveaways Bot v5.18.8 — публикует бесплатные игры И скидки Steam в сообщество ВК.

Начиная с v5.18.0:
1. Steam Search HTML (_merge_steam_search_games) — обходит лимит featuredcategories 10 specials/регион.
2. DLC/издания: cc=ru&l=russian, count=30.
3. CheapShark API — скидки GOG/Epic/Humble/Fanatical и др.
4. Дедуп 100% Steam ↔ раздачи: не публикуем одну игру дважды.
5. cleanup_orphan_covers: удаление старых обложек из static/covers.
6. _tg_escape: экранирование &, <, > для Telegram HTML.
7. make_collage: коллаж 2×2 для сборок раздач.
8. ENABLE_VKPLAY env: 0/false — отключить парсер VK Play.

v5.18.1:
9. Telegram-альбом для сборок раздач (images_urls).

v5.18.2:
10. Фикс «Исторического минимума»: строгое <, учёт цены 0.

v5.18.3:
11. CheapShark: браузерные заголовки.
12. Steam: лог [skip] ... уже в seen.

v5.18.4:
13. GamerPower: "itch.io" → "itchio".
14. CheapShark: убран savings= из URL, timeout 30 с.
15. ENABLE_VKPLAY по умолчанию 0.

v5.18.5:
16. upload_photo: разрешён vk2.a... (пользовательский токен VK ID) для wall-загрузки.
17. create_vk_poll: компактный JSON.

v5.18.6:
18. create_vk_poll: answers передаётся как JSON-массив строк ["Да","Нет","Уже есть"].

v5.18.7:
19. ВК-галерея для сборок: для giveaway_group из 2+ игр загружается отдельная
    обложка на каждую игру, в wall.post передаётся строка photo1,photo2,... —
    ВК показывает сетку/слайдер.

v5.18.8:
20. upload_photo: ретраи wall-загрузки (VK код 10 / пустой photo), убран
    ложный fallback через saveMessagesPhoto (messages-фото не показываются на стене).
21. Fallback загрузки обложек в фотоальбом сообщества (photos.getUploadServer +
    photos.save) через токен сообщества/пользователя.
22. Для сборок 2+ игр: если отдельные обложки не загрузились на стену —
    генерируется fallback-коллаж из уже скачанных обложек и грузится через wall/альбом.
"""

import os
import io
import re
import sys
import json
import time
import html
import random
import sqlite3
import shutil
import concurrent.futures
import urllib.request
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime, format_datetime
from datetime import datetime, timezone, timedelta, date
from zoneinfo import ZoneInfo

# ============================ ЛОГИРОВАНИЕ ============================

LOG_FILE = os.environ.get("BOT_LOG_FILE", "bot.log")
LOG_MAX_BYTES = 1024 * 1024


def log(*args, **kwargs):
    sep = kwargs.get("sep", " ")
    text = sep.join(str(a) for a in args)
    print(text)
    try:
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > LOG_MAX_BYTES:
            os.replace(LOG_FILE, LOG_FILE + ".1")
        with open(LOG_FILE, "a", encoding="utf-8") as _f:
            _f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except Exception:
        pass


# ============================ НАСТРОЙКИ ============================

TEMPLATE_DEAL = """🔥 СКИДКА | {rubric}

🎮 <b>{title}</b>

{lowest_badge}💰 <b>Цены:</b>
{prices}

{rating_block}{deadline_block}🔗 <b>Ссылка:</b> {link}

{cta}

#скидка #игры {hashtags}"""

TEMPLATE_GIVEAWAY_SINGLE = """Новая раздача в {rubric}

<b>{title}</b> — {summary}
{link}{deadline_block}

{cta}

#раздача #халява {hashtags}"""

TEMPLATE_GIVEAWAY_MULTI = """🎁 Новые раздачи | {rubric} ({count})

{items}

{cta}

#раздача #халява {hashtags}"""

TEMPLATE_GIVEAWAY_ITEM = """<b>{title}</b>
{summary}
{link}{deadline}"""

TEMPLATE_MYSTERY = """{emoji} ТАЙНАЯ РАЗДАЧА | {rubric}

▸ Mystery Game

{mystery_body}

{link}

#тайнаяраздача #халява"""

VK_API_VERSION = "5.199"
UA = "Mozilla/5.0 (VK Giveaways Bot)"
STEAM_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
STEAM_COOKIES = ("birthtime=568022401; lastagecheckage=1-January-1988; "
                 "wants_mature_content=1")

FEEDS = [
    ("Epic Games Store", "https://feed.eikowagenknecht.com/lootscraper_epic_game.xml", 40),
    ("itch.io", "https://feed.eikowagenknecht.com/lootscraper_itch_game.xml", 40),
    ("GOG", "https://feed.eikowagenknecht.com/lootscraper_gog_game.xml", 40),
    ("Humble", "https://feed.eikowagenknecht.com/lootscraper_humble_game.xml", 40),
    ("Steam", "https://feed.eikowagenknecht.com/lootscraper_steam_game.xml", 40),
    ("Халява (RU)", "https://vgtimes.ru/rss.xml", 40),
    ("PS Plus", "https://blog.playstation.com/category/ps-plus/feed/", 40),
]

AMAZON_FEED = ("Amazon Prime Gaming",
               "https://feed.eikowagenknecht.com/lootscraper_amazon_game.xml", 180)
AMAZON_WEEKDAY = 6

MAX_POSTS_PER_RUN = 1
POST_DELAY_SECONDS = 0
ONLY_FRESH_DAYS = 14
SEEN_TTL_DAYS = 30

DB_FILE = "bot.db"
HEALTH_FILE = "health.json"
RATINGS_FILE = "ratings_cache.json"
RSS_FILE = "feed.xml"
COVERS_DIR = os.environ.get("COVERS_DIR", "static/covers")
RATING_TTL_DAYS = 7

ENABLE_RU_TRANSLATION = os.environ.get("ENABLE_RU_TRANSLATION", "1") not in ("0", "false", "False")
TRANSLATE_TITLES = os.environ.get("TRANSLATE_TITLES", "0") in ("1", "true", "True", "yes")
TRANSLATE_CACHE_FILE = "translate_cache.json"
ENABLE_VKPLAY = os.environ.get("ENABLE_VKPLAY", "0") not in ("0", "false", "False")
ENABLE_CHEAPSHARK = os.environ.get("ENABLE_CHEAPSHARK", "1") not in ("0", "false", "False")

ENABLE_POLLS = True

CTA_TEXTS = [
    "Забрал? Плюсни 👍 — так я пойму, что постить чаще.",
    "Беги забирать, пока не одумались! 🏃‍♂️",
    "Твой бэклог пополнится. Согласен? 😉",
    "Халява не ждет! Успей кликнуть. ⏳",
    "Ставь лайк, если забрал! ❤️",
    "Отличный повод залипнуть на выходных. 🎮"
]

FREE_WEEKEND_MARKERS = (
    "free weekend", "freeweekend", "free week",
    "временно бесплатн", "бесплатных выходных", "бесплатные выходные",
)

CTA_WEEKEND_TEXT = "Играешь на выходных? Плюсни 👍 — так я пойму, что постить чаще."

MYSTERY_MARKERS = ("mystery game",)
EPIC_FREE_GAMES_URL = "https://store.epicgames.com/en-US/free-games"

MYSTERY_BODY = (
    "Epic держит название следующей бесплатной игры в секрете до "
    "самого старта раздачи. Как только игра раскроется — расскажем "
    "сразу: подписывайтесь, чтобы не пропустить."
)

POST_HOUR = 19
POST_MINUTE = 0
PUBLISH_SCHEDULED = True
SCHEDULE_TZ = "Europe/Moscow"
SLOT_MARGIN_MINUTES = 10

STEAM_REGIONS = [
    ("Россия", "ru", "RUB"),
    ("Казахстан", "kz", "KZT"),
    ("США", "us", "USD"),
]
STEAM_MIN_DISCOUNT = 50
STEAM_MAX_PER_RUN = 2
STEAM_MIN_RATING = 70

STEAM_EXTRA_MIN_DISCOUNT = 70
STEAM_MAX_EXTRA_PER_RUN = 1

CHEAPSHARK_MAX_PER_RUN = 2
CHEAPSHARK_MIN_SAVINGS = 70

BLOCK_WORDS = ["nsfw", "adult", "18+", "asset", "template"]

RUBRIC_FILTERS = {
    "Халява (RU)": ["раздача", "раздают", "бесплатно забрать", "халява"],
    "PS Plus": ["playstation plus monthly games"],
}

EMOJI = {
    "Epic Games Store": "🎁",
    "itch.io": "🕹️",
    "GamerPower": "🎮",
    "Epic Mobile (Android)": "📱",
    "Epic Mobile (iOS)": "📱",
    "GOG": "🎁",
    "Humble": "🎁",
    "Steam": "🎁",
    "Amazon Prime Gaming": "🗄",
    "App Store": "📱",
    "Google Play": "📱",
    "LootScraper": "🎁",
    "Халява (RU)": "🎁",
    "PS Plus": "🎮",
    "Скидки Steam": "🔥",
    "Скидки Steam (DLC)": "🧩",
    "Скидки (магазины)": "🛒",
    "VK Play": "🟦",
}

HASHTAGS = {
    "Epic Games Store": "#EpicGames",
    "Steam": "#Steam",
    "GOG": "#GOG",
    "Humble": "#HumbleBundle",
    "itch.io": "#itchio",
    "GamerPower": "#GamerPower",
    "Amazon Prime Gaming": "#PrimeGaming",
    "Халява (RU)": "#Халява",
    "PS Plus": "#PSPlus",
    "Скидки Steam": "#Steam",
    "Скидки Steam (DLC)": "#Steam",
    "Скидки (магазины)": "#скидки",
    "VK Play": "#VKPlay",
}

CURRENCY_SYMBOL = {"RUB": "₽", "KZT": "₸", "USD": "$", "EUR": "€"}


def rubric_hashtag(rubric):
    return HASHTAGS.get(rubric, "#игры")


# ============================ БАЗА ДАННЫХ (SQLite) ============================

class SeenDB:
    def __init__(self, db_path=DB_FILE):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, added_at TEXT)"
        )
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS published_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                text TEXT,
                link TEXT,
                image_url TEXT,
                cover_file TEXT,
                discount TEXT,
                published_at DATETIME
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS price_history (
                appid TEXT PRIMARY KEY,
                min_price_cents INTEGER,
                currency TEXT,
                last_updated DATETIME
            )
        """)
        self.conn.commit()

        if db_path != ":memory:":
            self._ensure_columns()
            self._migrate_from_json()
            self._cleanup()

    def _ensure_columns(self):
        try:
            cur = self.conn.cursor()
            cur.execute("PRAGMA table_info(seen)")
            cols = {r[1] for r in cur.fetchall()}
            if "added_at" not in cols:
                self.conn.execute("ALTER TABLE seen ADD COLUMN added_at TEXT")

            cur.execute("PRAGMA table_info(published_posts)")
            pcols = {r[1] for r in cur.fetchall()}
            if "cover_file" not in pcols:
                self.conn.execute("ALTER TABLE published_posts ADD COLUMN cover_file TEXT")
            if "discount" not in pcols:
                self.conn.execute("ALTER TABLE published_posts ADD COLUMN discount TEXT")

            self.conn.execute(
                "UPDATE seen SET added_at = ? WHERE added_at IS NULL",
                (datetime.now(timezone.utc).isoformat(),),
            )
            self.conn.commit()
        except Exception as e:
            log(f"[warn] _ensure_columns: {e}")

    def _migrate_from_json(self):
        if os.path.exists("seen.json"):
            try:
                with open("seen.json", encoding="utf-8") as f:
                    keys = json.load(f)
                    if keys:
                        now_iso = datetime.now(timezone.utc).isoformat()
                        self.conn.executemany(
                            "INSERT OR IGNORE INTO seen (key, added_at) VALUES (?, ?)",
                            [(k, now_iso) for k in keys],
                        )
                        self.conn.commit()
                os.replace("seen.json", "seen.json.migrated")
                log("[info] База seen.json успешно перенесена в bot.db")
            except Exception as e:
                log(f"[warn] Ошибка миграции seen.json: {e}")

    def _cleanup(self):
        now = datetime.now(timezone.utc)
        cutoff_day = (now - timedelta(days=7)).strftime("%Y-%m-%d")

        self.conn.execute(
            "DELETE FROM seen WHERE key LIKE '__sched:%' AND key < ?",
            (f"__sched:{cutoff_day}",),
        )
        self.conn.execute(
            "DELETE FROM seen WHERE key LIKE '__sched:digest:%' AND key < ?",
            (f"__sched:digest:{cutoff_day}",),
        )

        self.conn.execute(
            "UPDATE seen SET added_at = ? WHERE added_at IS NULL",
            (now.isoformat(),),
        )
        ttl_cutoff = (now - timedelta(days=SEEN_TTL_DAYS)).isoformat()
        self.conn.execute(
            "DELETE FROM seen WHERE added_at IS NOT NULL AND added_at < ? AND ("
            "key LIKE 'giveaway_title:%' OR key LIKE 'gamerpower:%' "
            "OR key LIKE 'vkplay:%' OR key LIKE 'epic-mystery:%' "
            "OR key LIKE 'cheapshark:%' "
            "OR key LIKE 'steam:%' OR key LIKE 'steam_extra:%' "
            "OR key LIKE 'http%')",
            (ttl_cutoff,),
        )
        self.conn.commit()

    def __contains__(self, key):
        cursor = self.conn.cursor()
        cursor.execute("SELECT 1 FROM seen WHERE key = ?", (key,))
        return cursor.fetchone() is not None

    def add(self, key):
        self.conn.execute(
            "INSERT OR IGNORE INTO seen (key, added_at) VALUES (?, ?)",
            (key, datetime.now(timezone.utc).isoformat()),
        )
        self.conn.commit()

    def __len__(self):
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM seen")
        return cursor.fetchone()[0]

    def log_post(self, title, text, link, image_url, cover_file="", discount=""):
        now_utc = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            "INSERT INTO published_posts "
            "(title, text, link, image_url, cover_file, discount, published_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (title, text, link, image_url, cover_file, discount, now_utc),
        )
        self.conn.commit()
        self.conn.execute(
            "DELETE FROM published_posts WHERE id NOT IN "
            "(SELECT id FROM published_posts ORDER BY id DESC LIMIT 50)"
        )
        self.conn.commit()

    def get_recent_posts(self, limit=20):
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT title, text, link, image_url, published_at FROM published_posts "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return cursor.fetchall()

    def get_min_price(self, appid, currency):
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT min_price_cents FROM price_history WHERE appid = ? AND currency = ?",
            (str(appid), currency),
        )
        row = cursor.fetchone()
        return row[0] if row else None

    def update_min_price(self, appid, price_cents, currency):
        self.conn.execute(
            """
            INSERT INTO price_history (appid, min_price_cents, currency, last_updated)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(appid) DO UPDATE SET
                min_price_cents = MIN(min_price_cents, excluded.min_price_cents),
                last_updated = excluded.last_updated
            """,
            (str(appid), price_cents, currency, datetime.now(timezone.utc).isoformat()),
        )
        self.conn.commit()


# ============================ HTTP ============================

def http_get(url, timeout=25, headers=None):
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def resolve_redirect(url):
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": STEAM_UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.geturl()
    except Exception:
        return url


def check_url_alive(url):
    if not url:
        return True
    try:
        req = urllib.request.Request(url, method="HEAD", headers={
            "User-Agent": STEAM_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status < 400
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            log(f"[warn] ссылка мертва (HTTP {e.code}): {url[:80]}")
            return False
        return True
    except Exception:
        return True


def shorten_url(url, token):
    if not url or not url.startswith("http"):
        return url
    try:
        resp = vk_api("utils.getShortLink", token, url=url)
        if "short_url" in resp:
            log(f"[ok] ссылка сокращена через ВК: {resp['short_url']}")
            return resp["short_url"]
    except Exception as e:
        log(f"[warn] ВК не сократил ссылку: {e}")

    try:
        req = urllib.request.Request(
            f"https://is.gd/create.php?format=simple&url={urllib.parse.quote(url)}",
            headers={"User-Agent": UA},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            short = r.read().decode("utf-8").strip()
            if short.startswith("http"):
                log(f"[ok] ссылка сокращена через is.gd: {short}")
                return short
    except Exception as e:
        log(f"[warn] is.gd не сократил ссылку: {e}")

    return url


# ============================ Отложка ============================

def get_publish_slot(rubric):
    tz = ZoneInfo(SCHEDULE_TZ)
    now = datetime.now(tz)

    if not PUBLISH_SCHEDULED:
        return None

    if rubric == "Epic Games Store":
        slot = now.replace(hour=POST_HOUR, minute=POST_MINUTE, second=0, microsecond=0)
        if slot <= now + timedelta(minutes=SLOT_MARGIN_MINUTES):
            slot += timedelta(days=1)
        return slot

    if 10 <= now.hour < 21:
        return None

    if now.hour >= 21:
        return (now + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    else:
        return now.replace(hour=10, minute=0, second=0, microsecond=0)


# ============================ RSS / Atom ============================

def _local(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _child(el, name):
    name = name.lower()
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _text(el, name):
    c = _child(el, name)
    return (c.text or "").strip() if c is not None else ""


def clean_summary(text):
    if not text:
        return ""
    t = html.unescape(str(text))
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def parse_feed(xml_bytes):
    root = ET.fromstring(xml_bytes)
    entries = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    items = list()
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

        summary = clean_summary(desc)[:400]

        items.append({
            "title": title,
            "link": link,
            "summary": summary,
            "published": published,
        })
    return items


def fetch_feed(url, attempts=2, timeout=40):
    for n in range(1, attempts + 1):
        try:
            items = parse_feed(http_get(url, timeout=timeout))
            log(f"[ok] лента: {url} — записей: {len(items)}")
            return items
        except Exception as e:
            log(f"[warn] лента недоступна (попытка {n}/{attempts}): {url} — {e}")
            if n < attempts:
                time.sleep(3)
    return list()


# ============================ GamerPower API ============================

def _parse_worth(raw):
    if not raw:
        return 0.0
    m = re.search(r"(\d+(?:[.,]\d+)?)", str(raw))
    if not m:
        return 0.0
    try:
        return float(m.group(1).replace(",", "."))
    except Exception:
        return 0.0


def fetch_gamerpower():
    platforms = ["pc", "steam", "epic-games-store", "ubisoft", "gog", "itchio"]
    all_items = {}

    for platform in platforms:
        url = f"https://www.gamerpower.com/api/giveaways?platform={platform}"
        try:
            data = json.loads(http_get(url, timeout=30).decode("utf-8", "ignore"))
            if not isinstance(data, list):
                log(f"[warn] GamerPower ({platform}): ответ не список")
                continue
            for it in data:
                if not isinstance(it, dict):
                    continue
                if it.get("status") != "Active" or it.get("type") != "Game":
                    continue

                raw_title = (it.get("title") or "").strip()
                if not raw_title:
                    continue

                stable_key = f"gamerpower:{raw_title.lower()}"
                if stable_key in all_items:
                    continue

                title = re.sub(r"\s+Giveaway\s*$", "", raw_title, flags=re.I).strip()
                title = re.sub(
                    r"\s*\((?:Epic Games|Steam|GOG|Ubisoft|EA|itch\.io|PC)[^)]*\)\s*",
                    " ", title, flags=re.I,
                ).strip()
                if not title:
                    title = raw_title

                pub = None
                try:
                    pub = datetime.strptime(
                        it.get("published_date", ""), "%Y-%m-%d %H:%M:%S"
                    ).replace(tzinfo=timezone.utc)
                except Exception:
                    pass

                all_items[stable_key] = {
                    "key": stable_key,
                    "title": title,
                    "link": it.get("open_giveaway_url", ""),
                    "summary": clean_summary(it.get("description") or "")[:300],
                    "published": pub,
                    "image_url": it.get("image", ""),
                    "worth": _parse_worth(it.get("worth")),
                    "end_date": it.get("end_date"),
                }
        except Exception as e:
            log(f"[warn] GamerPower ({platform}) недоступен: {e}")

    items = list(all_items.values())
    log(f"[ok] GamerPower — уникальных записей: {len(items)}")
    return items


# ============================ VK Play API ============================

def fetch_vkplay_deals(seen):
    if not ENABLE_VKPLAY:
        return []

    results = []

    endpoints = [
        ("https://vkplay.ru/play/discount/", "html"),
        ("https://vkplay.ru/api/catalog/games/?discount=true&limit=30", "json"),
        ("https://api.vkplay.ru/play/catalog/games/?discount=true&limit=30", "json"),
    ]

    for url, mode in endpoints:
        if results:
            break
        try:
            raw = http_get(
                url, timeout=15,
                headers={
                    "User-Agent": STEAM_UA,
                    "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
                },
            ).decode("utf-8", "ignore")

            items = []
            if mode == "json":
                try:
                    data = json.loads(raw)
                except Exception:
                    log(f"[warn] VK Play ({url}): не JSON")
                    continue
                if isinstance(data, dict):
                    items = (
                        data.get("items") or data.get("results")
                        or data.get("games") or data.get("data") or []
                    )
                elif isinstance(data, list):
                    items = data
            else:
                m = re.search(r'window\.__INITIAL_STATE__\s*=\s*({.*?});', raw, re.DOTALL)
                if m:
                    try:
                        state = json.loads(m.group(1))
                        for k in ("games", "items", "catalog", "promo"):
                            v = state.get(k)
                            if isinstance(v, list) and v:
                                items = v
                                break
                    except Exception:
                        pass

            for it in items:
                if not isinstance(it, dict):
                    continue
                title = it.get("name") or it.get("title") or ""
                if not title:
                    continue

                game_id = it.get("id") or it.get("game_id") or title
                key = f"vkplay:{game_id}"
                if key in seen:
                    continue

                link = it.get("url") or it.get("link") or it.get("web_url") or ""
                if not link:
                    continue
                if not link.startswith("http"):
                    link = "https://vkplay.ru" + (
                        link if link.startswith("/") else "/" + link
                    )

                img_url = (
                    it.get("image") or it.get("cover")
                    or it.get("image_url") or it.get("cover_url") or ""
                )
                if img_url and not img_url.startswith("http"):
                    img_url = "https://vkplay.ru" + (
                        img_url if img_url.startswith("/") else "/" + img_url
                    )

                pct_raw = it.get("discount_percent") or it.get("discount") or 0
                try:
                    pct = int(pct_raw)
                except (ValueError, TypeError):
                    pct = 0

                price = it.get("price") or it.get("final_price") or 0
                try:
                    price = int(price)
                except (ValueError, TypeError):
                    price = 0

                is_free = (pct == 0 and price == 0)
                if is_free:
                    discount_text = "Бесплатно"
                    pct_rank = 100
                elif pct > 0:
                    discount_text = f"−{pct}%"
                    pct_rank = pct
                else:
                    continue

                results.append({
                    "title": title,
                    "link": link,
                    "image_url": img_url,
                    "discount": {"VK Play": discount_text},
                    "pct": pct_rank,
                    "rating": (None, None, 0),
                    "key": key,
                })
        except Exception as e:
            log(f"[warn] VK Play ({url}) не отдал данные: {e}")

    if results:
        log(f"[ok] VK Play — записей: {len(results)}")
    else:
        log("[info] VK Play — ничего не найдено (API мог быть недоступен)")
    return results


# ============================ CheapShark API ============================

def fetch_cheapshark_deals(seen, cache=None, min_savings=None, limit=None):
    if not ENABLE_CHEAPSHARK:
        return []
    if min_savings is None:
        min_savings = CHEAPSHARK_MIN_SAVINGS
    if limit is None:
        limit = CHEAPSHARK_MAX_PER_RUN

    cs_headers = {
        "User-Agent": STEAM_UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
    }

    try:
        stores_raw = json.loads(
            http_get("https://www.cheapshark.com/api/1.0/stores",
                     timeout=30, headers=cs_headers)
            .decode("utf-8", "ignore")
        )
        stores = {str(s.get("storeID")): s.get("storeName", "") for s in stores_raw}
    except Exception as e:
        log(f"[warn] CheapShark stores недоступны: {e}")
        stores = {}

    url = (
        "https://www.cheapshark.com/api/1.0/deals"
        "?pageSize=40&sortBy=Savings&desc=1"
    )
    try:
        deals = json.loads(
            http_get(url, timeout=30, headers=cs_headers)
            .decode("utf-8", "ignore")
        )
        if not isinstance(deals, list):
            log("[warn] CheapShark: ответ не список")
            return []
    except Exception as e:
        log(f"[warn] CheapShark deals недоступны: {e}")
        return []

    out = []
    for d in deals:
        sid = str(d.get("storeID", ""))
        if sid == "1":
            continue
        title = html.unescape(d.get("title") or "").strip()
        if not title:
            continue
        if any(w in title.lower() for w in BLOCK_WORDS):
            continue

        try:
            savings = int(float(d.get("savings") or 0))
        except Exception:
            savings = 0
        if savings < min_savings:
            continue

        rating_pct = None
        if d.get("steamRatingPercent") not in (None, "", "0"):
            try:
                rating_pct = int(float(d["steamRatingPercent"]))
            except Exception:
                pass
        if rating_pct is not None and rating_pct < STEAM_MIN_RATING:
            continue

        deal_id = d.get("dealID") or ""
        key = f"cheapshark:{deal_id}"
        if key in seen:
            continue

        gt = giveaway_title_key(title)
        if gt and gt in seen:
            continue

        try:
            normal = float(d.get("normalPrice") or 0)
            sale = float(d.get("salePrice") or 0)
        except Exception:
            normal, sale = 0.0, 0.0

        store_name = stores.get(sid) or f"Store {sid}"
        steam_appid = d.get("steamAppID") or ""
        img_url = steam_header_url(steam_appid) if steam_appid else ""
        total = 0
        try:
            total = int(float(d.get("steamRatingCount") or 0))
        except Exception:
            total = 0

        out.append({
            "title": title,
            "link": f"https://www.cheapshark.com/redirect?dealID={deal_id}",
            "image_url": img_url,
            "discount": {
                store_name: f"{normal:.2f}$ → {sale:.2f}$ (−{savings}%)"
            },
            "rating": (
                rating_desc_ru(rating_pct) if rating_pct else "",
                rating_pct,
                total,
            ),
            "key": key,
            "pct": savings,
            "is_lowest": False,
        })

    out.sort(key=lambda x: x["pct"], reverse=True)
    out = out[:limit]
    if out:
        log(f"[ok] CheapShark — скидок к публикации: {len(out)}")
    return out


# ============================ RSS Генератор ============================

def generate_rss(db):
    posts = db.get_recent_posts(20)
    rss_items = []

    if posts:
        for title, text, link, image_url, pub_date in posts:
            try:
                dt = datetime.fromisoformat(pub_date)
                pub_rfc = format_datetime(dt)
            except Exception:
                pub_rfc = format_datetime(datetime.now(timezone.utc))

            safe_title = html.escape(title)
            safe_text = html.escape(text)
            safe_link = html.escape(link)
            safe_img = html.escape(image_url) if image_url else ""

            content = (
                f'<img src="{safe_img}" /><br/><br/>{safe_text}'
                if safe_img else safe_text
            )

            item = f"""
            <item>
                <title>{safe_title}</title>
                <link>{safe_link}</link>
                <description><![CDATA[{content}]]></description>
                <pubDate>{pub_rfc}</pubDate>
            </item>
            """
            rss_items.append(item)

    rss_content = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
        <channel>
            <title>VK Giveaways Bot Feed</title>
            <link>https://vk.com/newsdg</link>
            <description>Раздачи игр и скидки Steam</description>
            <language>ru</language>
            {''.join(rss_items)}
        </channel>
    </rss>
    """
    try:
        with open(RSS_FILE, "w", encoding="utf-8") as f:
            f.write(rss_content)
        log(f"[ok] RSS-лента обновлена: {RSS_FILE}")
    except Exception as e:
        log(f"[warn] Не удалось сохранить {RSS_FILE}: {e}")


# ============================ Кэш рейтингов ============================

def load_ratings_cache():
    if os.path.exists(RATINGS_FILE):
        try:
            with open(RATINGS_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_ratings_cache(cache):
    try:
        tmp = RATINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        os.replace(tmp, RATINGS_FILE)
    except Exception as e:
        log(f"[warn] {RATINGS_FILE} не сохранён: {e}")


# ============================ Перевод на русский ============================

CYRILLIC_RE = re.compile(r'[а-яёА-ЯЁ]')
LETTERS_RE = re.compile(r'[A-Za-zА-Яа-яЁё]')


def load_translate_cache():
    if os.path.exists(TRANSLATE_CACHE_FILE):
        try:
            with open(TRANSLATE_CACHE_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_translate_cache(cache):
    try:
        tmp = TRANSLATE_CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        os.replace(tmp, TRANSLATE_CACHE_FILE)
    except Exception as e:
        log(f"[warn] {TRANSLATE_CACHE_FILE} не сохранён: {e}")


def _is_mostly_russian(text):
    if not text:
        return True
    cyr = len(CYRILLIC_RE.findall(text))
    letters = len(LETTERS_RE.findall(text))
    if letters == 0:
        return True
    return (cyr / letters) >= 0.3


def _translate_google(text):
    try:
        q = urllib.parse.quote(text)
        url = ("https://translate.googleapis.com/translate_a/single"
               f"?client=gtx&sl=auto&tl=ru&dt=t&q={q}")
        raw = http_get(url, timeout=10, headers={"User-Agent": STEAM_UA}).decode("utf-8", "ignore")
        data = json.loads(raw)
        parts = []
        for seg in (data[0] if data and isinstance(data[0], list) else []):
            if isinstance(seg, list) and seg and isinstance(seg[0], str):
                parts.append(seg[0])
        return "".join(parts).strip()
    except Exception:
        return ""


def _translate_mymemory(text):
    try:
        url = ("https://api.mymemory.translated.net/get?q="
               f"{urllib.parse.quote(text[:450])}&langpair=en|ru")
        raw = http_get(url, timeout=10, headers={"User-Agent": STEAM_UA}).decode("utf-8", "ignore")
        data = json.loads(raw)
        tr = ((data.get("responseData") or {}).get("translatedText") or "").strip()
        if tr and not tr.startswith("MYMEMORY WARNING") and tr.lower() != text.lower():
            return tr
    except Exception:
        pass
    return ""


def translate_to_ru(text, cache):
    if not ENABLE_RU_TRANSLATION or not text or _is_mostly_russian(text):
        return text
    text = text.strip()
    if len(text) > 600:
        text = text[:597].rsplit(" ", 1)[0] + "..."
    key = f"ru:{text}"
    if key in cache:
        return cache[key]

    translated = _translate_google(text)
    if not translated:
        translated = _translate_mymemory(text)
    if translated:
        cache[key] = translated
        return translated
    return text


def _clean_english_title(title):
    t = (title or "").strip()
    t = re.sub(
        r'^(?:Epic Games Store|Epic Games|Steam|GOG|Humble)\s*\([^)]*\)\s*[-\u2013\u2014]\s*',
        '', t, flags=re.I,
    )
    t = re.sub(
        r'\s*\((?:Epic Games|Steam|GOG|Ubisoft|EA|itch\.io|PC)[^)]*\)\s*',
        ' ', t, flags=re.I,
    )
    t = re.sub(r'\s+Giveaway\s*$', '', t, flags=re.I)
    t = re.sub(r'\bSteam Key\b', 'ключ Steam', t, flags=re.I)
    t = re.sub(r'\bPlayStation Plus Monthly Games\b', 'Игры месяца PlayStation Plus', t, flags=re.I)
    t = re.sub(r'\s+', ' ', t).strip()
    return t or title


def localize_item(it, cache):
    title = _clean_english_title(it.get("title", ""))
    if TRANSLATE_TITLES:
        title = translate_to_ru(title, cache)
    summary = translate_to_ru(it.get("summary", ""), cache)
    it["title"] = title
    it["summary"] = summary
    return it


def localize_deal(deal, cache):
    if TRANSLATE_TITLES:
        deal["title"] = translate_to_ru(_clean_english_title(deal.get("title", "")), cache)
    return deal


# ============================ Скидки Steam ============================

def _parse_price_to_cents(s):
    if not s:
        return None
    if "Бесплатно" in s or "Free" in s:
        return 0
    t = re.sub(r"[^\d.,]", "", str(s)).replace(",", ".")
    if not t:
        return None
    try:
        if "." in t:
            return int(round(float(t) * 100))
        return int(t) * 100
    except Exception:
        return None


def _merge_steam_search_games(games, seen, pages=2, count=50):
    row_re = re.compile(
        r'<a\b[^>]*?\bdata-ds-appid="(\d+)"[^>]*>.*?</a>',
        re.S,
    )
    for page in range(pages):
        params = urllib.parse.urlencode({
            "query": "", "start": page * count, "count": count,
            "specials": 1, "category1": 998,
            "cc": "ru", "l": "russian", "infinite": 1,
        })
        url = f"https://store.steampowered.com/search/results/?{params}"
        try:
            data = json.loads(
                http_get(url, timeout=25, headers={"User-Agent": STEAM_UA})
                .decode("utf-8", "ignore")
            )
        except Exception as e:
            log(f"[warn] Steam search page {page} недоступна: {e}")
            break

        html_str = html.unescape(data.get("search_html", ""))
        for m in row_re.finditer(html_str):
            block = m.group(0)
            appid = m.group(1)
            if f"steam:{appid}" in seen:
                continue

            tm = re.search(r'<span class="title">([^<]+)</span>', block)
            dm = re.search(r'data-discount="(\d+)"', block)
            om = re.search(r'<div class="discount_original_price">([^<]+)</div>', block)
            fm = re.search(r'<div class="discount_final_price">([^<]+)</div>', block)
            if not (tm and dm and om and fm):
                continue

            pct = int(dm.group(1))
            if pct < STEAM_MIN_DISCOUNT:
                continue

            title = html.unescape(tm.group(1)).strip()
            orig_s = html.unescape(om.group(1)).strip()
            final_s = html.unescape(fm.group(1)).strip()

            rating_pct = None
            rtm = re.search(r'data-tooltip-html="([^"]+)"', block)
            if rtm:
                tip = html.unescape(rtm.group(1))
                pm = re.search(r'(\d{1,3})\s*%', tip)
                if pm:
                    rating_pct = int(pm.group(1))

            g = games.setdefault(appid, {
                "title": title,
                "discount": dict(),
                "pct_max": 0,
                "final_price_cents": None,
                "currency": None,
                "rating_hint": None,
            })
            if not g.get("title"):
                g["title"] = title
            g["discount"]["Россия"] = f"{orig_s} → {final_s} (−{pct}%)"
            g["pct_max"] = max(g["pct_max"], pct)
            g["final_price_cents"] = _parse_price_to_cents(final_s)
            g["currency"] = "RUB"
            if rating_pct is not None:
                g["rating_hint"] = (rating_pct, 0)
        time.sleep(0.5)


def fmt_price(cents, currency):
    sym = CURRENCY_SYMBOL.get(currency, currency)
    value = cents / 100
    if value == int(value):
        text = f"{int(value):,}".replace(",", " ")
    else:
        text = f"{value:,.2f}".replace(",", " ")
    return f"{text} {sym}"


def steam_header_url(appid):
    return f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/capsule_616x353.jpg"


def rating_desc_ru(pct):
    if pct >= 95: return "Крайне положительные"
    if pct >= 80: return "Очень положительные"
    if pct >= 70: return "В основном положительные"
    if pct >= 40: return "Смешанные"
    if pct >= 20: return "В основном отрицательные"
    return "Отрицательные"


REVIEW_TOOLTIP_RE = re.compile(
    r'data-tooltip-html="([^"<]+)<br>\s*(\d{1,3})% of the '
    r'([\d,\s\u00a0\u202f]+?) user reviews', re.I)


def _parse_rating_from_page(page):
    m = REVIEW_TOOLTIP_RE.search(page)
    if not m:
        return None
    pct = int(m.group(2))
    total = int(re.sub(r"[^\d]", "", m.group(3)) or 0)
    return pct, rating_desc_ru(pct), total


def _fetch_steam_rating_uncached(appid):
    hdrs = {"User-Agent": STEAM_UA,
            "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,ru;q=0.8"}
    last_err = ""

    try:
        url = (f"https://api.steampowered.com/IAppReviews/GetReviewSummary/v1/"
               f"?appid={appid}&l=russian")
        raw = http_get(url, timeout=15, headers=hdrs).decode("utf-8", "ignore")
        data = json.loads(raw)
        rs = (data.get("response") or dict()).get("review_summary") or dict()
        pct = rs.get("positive_percent")
        if pct is not None:
            pct = int(pct)
            total = int(rs.get("num_reviews") or 0)
            if total > 0:
                return pct, rating_desc_ru(pct), total
        last_err = "review_summary пуст"
    except Exception as e:
        last_err = f"web api: {e}"
    time.sleep(1)

    for lang in ("english", "all"):
        try:
            url = (f"https://store.steampowered.com/appreviews/{appid}"
                   f"?json=1&language={lang}&purchase_type=all&num_per_page=0")
            raw = http_get(url, timeout=15, headers=hdrs).decode("utf-8", "ignore")
            data = None
            try:
                data = json.loads(raw)
            except Exception:
                pass
            if data is not None:
                if data.get("success"):
                    s = data.get("query_summary") or dict()
                    total = int(s.get("total_reviews") or 0)
                    pos = int(s.get("total_positive") or 0)
                    if total > 0:
                        p = round(pos / total * 100)
                        return p, rating_desc_ru(p), total
                    last_err = "query_summary пуст"
                else:
                    last_err = f"success={data.get('success')}"
            else:
                r = _parse_rating_from_page(raw)
                if r:
                    return r
        except Exception as e:
            last_err = str(e)
        time.sleep(1)

    try:
        page_url = f"https://store.steampowered.com/app/{appid}/?l=english"
        h = dict(hdrs)
        h["Cookie"] = STEAM_COOKIES
        h["Referer"] = "https://store.steampowered.com/"
        page = http_get(page_url, timeout=20, headers=h).decode("utf-8", "ignore")
        r = _parse_rating_from_page(page)
        if r:
            return r
        if "Welcome to Steam" in page:
            last_err = "страница = заглушка (фильтр Steam)"
        else:
            last_err = "страница без рейтинга"
    except Exception as e:
        last_err = str(e)

    try:
        raw = http_get(f"https://steamspy.com/api.php?request=appdetails&appid={appid}",
                       timeout=20)
        d = json.loads(raw.decode("utf-8", "ignore"))
        pos = int(d.get("positive") or 0)
        neg = int(d.get("negative") or 0)
        total = pos + neg
        if total > 0:
            pct = round(pos / total * 100)
            return pct, rating_desc_ru(pct), total
        last_err = "steamspy пуст"
    except Exception as e:
        last_err = f"steamspy: {e}"

    log(f"[warn] отзывы не получены для {appid}: {last_err}")
    return None, "", 0


def fetch_steam_rating(appid, cache):
    if cache is None:
        return _fetch_steam_rating_uncached(appid)

    now = datetime.now(timezone.utc)
    if str(appid) in cache:
        cached = cache[str(appid)]
        try:
            updated = datetime.fromisoformat(cached["updated"])
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
            if (now - updated).days < RATING_TTL_DAYS:
                return cached["pct"], cached["desc"], cached["total"]
        except Exception:
            pass

    pct, desc, total = _fetch_steam_rating_uncached(appid)

    if pct is not None:
        cache[str(appid)] = {
            "pct": pct,
            "desc": desc,
            "total": total,
            "updated": now.isoformat(timespec="seconds"),
        }
    return pct, desc, total



def fetch_steam_deals(regions, min_discount, limit, seen, cache=None):
    url_tpl = "https://store.steampowered.com/api/featuredcategories?cc={}&l=russian"

    def fetch_region(label, cc, cur):
        try:
            data = json.loads(
                http_get(url_tpl.format(cc), headers={"User-Agent": STEAM_UA})
                .decode("utf-8", "ignore")
            )
            return label, cur, data
        except Exception as e:
            log(f"[warn] Steam specials ({cc}) недоступны: {e}")
            return label, cur, None

    games = dict()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(regions)) as executor:
        futures = [executor.submit(fetch_region, l, c, u) for l, c, u in regions]
        for future in concurrent.futures.as_completed(futures):
            label, cur, data = future.result()
            if not data:
                continue
            items = ((data.get("specials") or dict()).get("items")) or list()
            qualifying = [i for i in items if i.get("discounted")
                          and (i.get("discount_percent") or 0) >= min_discount]
            log(f"[info] specials ({label}): всего {len(items)}, "
                f"со скидкой ≥{min_discount}%: {len(qualifying)}")
            for it in items:
                pct = it.get("discount_percent") or 0
                if not it.get("discounted") or pct < min_discount:
                    continue
                orig = it.get("original_price") or 0
                final = it.get("final_price") or 0
                appid = it.get("id")

                if final <= 0:
                    if orig > 0:
                        pct = max(pct, 100)
                        g = games.setdefault(appid, {
                            "title": it.get("name", ""),
                            "discount": dict(),
                            "pct_max": 0,
                            "final_price_cents": None,
                            "currency": None,
                            "rating_hint": None,
                        })
                        g["discount"][label] = (
                            f"{fmt_price(orig, it.get('currency', cur))} → Бесплатно (100%)"
                        )
                        g["pct_max"] = max(g["pct_max"], 100)
                        if label == "Россия":
                            g["final_price_cents"] = 0
                            g["currency"] = "RUB"
                    else:
                        log(f"[skip] {it.get('name', appid)}: final=0 orig=0 (постоянно бесплатна)")
                    continue

                g = games.setdefault(appid, {
                    "title": it.get("name", ""),
                    "discount": dict(),
                    "pct_max": 0,
                    "final_price_cents": None,
                    "currency": None,
                    "rating_hint": None,
                })
                g["discount"][label] = (
                    f"{fmt_price(orig, it.get('currency', cur))} → "
                    f"{fmt_price(final, it.get('currency', cur))} (−{pct}%)"
                )
                g["pct_max"] = max(g["pct_max"], pct)

                if label == "Россия":
                    g["final_price_cents"] = final
                    g["currency"] = "RUB"

    _merge_steam_search_games(games, seen, pages=2, count=50)

    out = list()
    for appid, g in games.items():
        if not g["discount"]:
            continue
        key = f"steam:{appid}"
        if key in seen:
            log(f"[skip] {g.get('title', appid)}: уже в seen")
            continue

        hint = g.get("rating_hint")
        if hint:
            rating_pct, n_reviews = hint
            rating_desc = rating_desc_ru(rating_pct)
        else:
            rating_pct, rating_desc, n_reviews = fetch_steam_rating(appid, cache)

        min_required_discount = 70
        if rating_pct is not None:
            if rating_pct < STEAM_MIN_RATING:
                log(f"[skip] {g['title']}: рейтинг {rating_pct}% — "
                    f"ниже порога {STEAM_MIN_RATING}%")
                continue
            if rating_pct >= 90:
                min_required_discount = 50
            elif rating_pct >= 80:
                min_required_discount = 60

        if g["pct_max"] < min_required_discount:
            log(f"[skip] {g['title']}: скидка {g['pct_max']}% ниже планки "
                f"{min_required_discount}% для рейтинга {rating_pct}%")
            continue

        if rating_pct is None:
            log(f"[info] {g['title']}: рейтинг не получен — публикую без проверки (скидка {g['pct_max']}%)")

        is_lowest = False
        if g.get("final_price_cents") is not None and g.get("currency"):
            old_min = seen.get_min_price(appid, g["currency"])
            if old_min is not None and g["final_price_cents"] < old_min:
                is_lowest = True
                log(f"[info] {g['title']}: ИСТОРИЧЕСКИЙ МИНИМУМ! ({g['final_price_cents']} < {old_min})")
            seen.update_min_price(appid, g["final_price_cents"], g["currency"])

        out.append({
            "title": g["title"],
            "link": f"https://store.steampowered.com/app/{appid}/",
            "image_url": steam_header_url(appid),
            "discount": g["discount"],
            "rating": (rating_desc, rating_pct, n_reviews),
            "key": key,
            "pct": g["pct_max"],
            "is_lowest": is_lowest,
        })
    out.sort(key=lambda d: d["pct"], reverse=True)
    out = out[:limit]
    if out:
        log(f"[ok] Steam скидок к публикации: {len(out)}")
    return out


# ============================ Скидки Steam (DLC и Издания) ============================

DLC_PATTERN = re.compile(
    r'data-ds-(?:appid|bundleid)="(\d+)".*?'
    r'<span class="title">([^<]+)</span>.*?'
    r'<div class="discount_block.*?data-discount="(\d+)".*?'
    r'<div class="discount_original_price">([^<]+)</div>.*?'
    r'<div class="discount_final_price">([^<]+)</div>',
    re.DOTALL
)


def fetch_steam_extra_deals(seen):
    results = []
    for cat_name, cat_id in [("DLC", "21"), ("Издание", "996")]:
        url = (
            f"https://store.steampowered.com/search/results/"
            f"?query&start=0&count=30&specials=1&category1={cat_id}"
            f"&cc=ru&l=russian&infinite=1"
        )
        try:
            data = json.loads(
                http_get(url, headers={"User-Agent": STEAM_UA}).decode("utf-8", "ignore")
            )
            html_str = data.get("search_html", "")
            for m in DLC_PATTERN.finditer(html_str):
                item_id = m.group(1)
                title = html.unescape(m.group(2))
                pct = int(m.group(3))
                orig_price = m.group(4).strip()
                final_price = m.group(5).strip()

                if pct < STEAM_EXTRA_MIN_DISCOUNT:
                    continue

                key = f"steam_extra:{item_id}"
                if key in seen:
                    continue

                link = (f"https://store.steampowered.com/"
                        f"{'bundle' if cat_id == '996' else 'app'}/{item_id}/")
                img_url = f"https://cdn.cloudflare.steamstatic.com/steam/apps/{item_id}/header.jpg"

                results.append({
                    "title": f"{title} ({cat_name})",
                    "link": link,
                    "image_url": img_url,
                    "discount": {"Россия": f"{orig_price} → {final_price} (−{pct}%)"},
                    "pct": pct,
                    "rating": (None, None, 0),
                    "key": key,
                })
        except Exception as e:
            log(f"[warn] Steam {cat_name} недоступны: {e}")

    results.sort(key=lambda x: x["pct"], reverse=True)
    return results[:STEAM_MAX_EXTRA_PER_RUN]


# ============================ Картинки ============================

OG_IMAGE_RE = re.compile(
    r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', re.I)
OG_IMAGE_RE2 = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', re.I)


def fetch_page_image(page_url):
    try:
        page = http_get(page_url, timeout=20,
                        headers={"User-Agent": STEAM_UA,
                                 "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8"}
                        ).decode("utf-8", "ignore")
        m = OG_IMAGE_RE.search(page) or OG_IMAGE_RE2.search(page)
        if m:
            log(f"[ok] og:image найден: {m.group(1)[:90]}")
            return m.group(1)
        log("[warn] og:image на странице не найден — пост выйдет без картинки")
    except Exception as e:
        log(f"[warn] страница раздачи недоступна: {e}")
    return ""


STORE_LINK_PATTERNS = [
    r'https?://store\.epicgames\.com/[^\s"\'<>()]+',
    r'https?://store\.steampowered\.com/app/[^\s"\'<>()]+',
    r'https?://(?:www\.)?gog\.com/[^\s"\'<>()]+',
    r'https?://(?:www\.)?humblebundle\.com/(?:games|store|bundle)/[^\s"\'<>()]+',
    r'https?://store\.playstation\.com/[^\s"\'<>()]+',
    r'https?://[^\s"\'<>()]*itch\.io/[^\s"\'<>()]+',
    r'https?://(?:play\.google\.com|apps\.apple\.com)/[^\s"\'<>()]+',
]

GENERIC_STORE_LINKS = (
    "store.epicgames.com/free-games",
    "store.epicgames.com/en-US/free-games",
)

STORE_DOMAINS = (
    "store.epicgames.com", "store.steampowered.com",
    "gog.com", "humblebundle.com", "store.playstation.com",
    "itch.io", "play.google.com", "apps.apple.com",
)


def find_store_links(article_url):
    try:
        page = http_get(article_url, timeout=20,
                        headers={"User-Agent": STEAM_UA,
                                 "Referer": "https://www.google.com/"}
                        ).decode("utf-8", "ignore")
    except Exception as e:
        log(f"[warn] статья не открылась: {e}")
        return []

    links = []
    for pat in STORE_LINK_PATTERNS:
        for m in re.finditer(pat, page):
            url = m.group(0).rstrip('",;').replace("&amp;", "&")
            if not any(g in url for g in GENERIC_STORE_LINKS):
                if url not in links:
                    links.append(url)
    return links


def to_jpeg(data):
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        log(f"[ok] картинка конвертирована в JPEG ({len(buf.getvalue())} байт)")
        return buf.getvalue()
    except Exception as e:
        log(f"[warn] конвертация в JPEG не удалась: {e}")
        return b""


def make_placeholder_image(title, discount_text=""):
    try:
        from PIL import Image, ImageDraw, ImageFont

        W, H = 616, 353
        img = Image.new("RGBA", (W, H), (24, 26, 38, 255))
        draw = ImageDraw.Draw(img)

        for y in range(H):
            t = y / max(1, H - 1)
            r = int(22 + 26 * t)
            g = int(26 + 28 * t)
            b = int(40 + 44 * t)
            draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

        draw.ellipse([(W - 190, -70), (W + 50, 170)], fill=(60, 80, 140, 55))
        draw.ellipse([(-80, H - 130), (180, H + 110)], fill=(140, 50, 70, 55))

        try:
            font_center = ImageFont.truetype("font.ttf", 34)
        except Exception:
            font_center = ImageFont.load_default()

        text = clean_title(title or "Розыгрыш")
        if len(text) > 26:
            text = text[:24].rstrip() + "..."

        bbox = draw.textbbox((0, 0), text, font=font_center)
        tw = bbox[2] - bbox[0]
        tx = (W - tw) // 2
        ty = 110
        draw.text((tx + 2, ty + 2), text, font=font_center, fill=(0, 0, 0, 140))
        draw.text((tx, ty), text, font=font_center, fill=(255, 255, 255, 240))

        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=90)
        base = buf.getvalue()
        log("[ok] сгенерирована картинка-заглушка")
        return brand_image(base, title, discount_text)
    except Exception as e:
        log(f"[warn] заглушка не сгенерирована: {e}")
        return b""


def make_collage(items, discount_text="FREE"):
    try:
        from PIL import Image
    except Exception as e:
        log(f"[warn] make_collage: {e}")
        return b""

    imgs = []
    for it in items[:4]:
        iu = it.get("image_url") or ""
        if not iu:
            continue
        raw = download_image(iu, it.get("link", ""))
        if not raw:
            continue
        raw = to_jpeg(raw) or raw
        try:
            im = Image.open(io.BytesIO(raw)).convert("RGBA")
            imgs.append(im)
        except Exception:
            pass

    if len(imgs) < 2:
        return b""

    cell_w, cell_h = 400, 225
    canvas = Image.new("RGBA", (cell_w * 2, cell_h * 2), (18, 20, 30, 255))
    for i, im in enumerate(imgs[:4]):
        im.thumbnail((cell_w, cell_h), Image.Resampling.LANCZOS)
        x = (i % 2) * cell_w + (cell_w - im.width) // 2
        y = (i // 2) * cell_h + (cell_h - im.height) // 2
        canvas.paste(im, (x, y))

    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, "JPEG", quality=90)
    log("[ok] коллаж собран из первых 4 обложек")
    return brand_image(buf.getvalue(), f"Подборка | {len(items)} игр", discount_text)


def make_collage_from_blobs(blobs, discount_text="FREE"):
    """Коллаж 2×2 из уже скачанных/забрендированных обложек (bytes)."""
    try:
        from PIL import Image
    except Exception as e:
        log(f"[warn] make_collage_from_blobs: {e}")
        return b""

    imgs = []
    for b in (blobs or [])[:4]:
        try:
            imgs.append(Image.open(io.BytesIO(b)).convert("RGBA"))
        except Exception:
            pass
    if len(imgs) < 2:
        return b""

    cell_w, cell_h = 400, 225
    canvas = Image.new("RGBA", (cell_w * 2, cell_h * 2), (18, 20, 30, 255))
    for i, im in enumerate(imgs[:4]):
        im.thumbnail((cell_w, cell_h), Image.Resampling.LANCZOS)
        x = (i % 2) * cell_w + (cell_w - im.width) // 2
        y = (i // 2) * cell_h + (cell_h - im.height) // 2
        canvas.paste(im, (x, y))

    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, "JPEG", quality=90)
    log(f"[ok] fallback-коллаж из {len(imgs)} обложек")
    return brand_image(buf.getvalue(), f"Подборка | {len(blobs)} игр", discount_text)


def brand_image(img_bytes, title, discount_text):
    try:
        from PIL import Image, ImageDraw, ImageFont
        img = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
        width, height = img.size

        overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        draw.rectangle([(0, height - 80), (width, height)], fill=(0, 0, 0, 180))
        img = Image.alpha_composite(img, overlay)

        try:
            font_big = ImageFont.truetype("font.ttf", 45)
            font_small = ImageFont.truetype("font.ttf", 26)
        except Exception:
            font_big = ImageFont.load_default()
            font_small = ImageFont.load_default()

        draw = ImageDraw.Draw(img)

        if discount_text:
            draw.rounded_rectangle(
                [(20, 20), (160, 80)],
                radius=10,
                fill=(220, 20, 20, 255),
                outline=(255, 255, 255, 255),
                width=3,
            )
            draw.text((35, 23), discount_text, font=font_big, fill=(255, 255, 255, 255))

        try:
            logo = Image.open("logo.png").convert("RGBA")
            logo_size = (80, 80)
            logo = logo.resize(logo_size, Image.Resampling.LANCZOS)
            mask = Image.new('L', logo_size, 0)
            draw_mask = ImageDraw.Draw(mask)
            draw_mask.ellipse((0, 0) + logo_size, fill=255)
            logo_x = width - logo_size[0] - 20
            logo_y = 20
            img.paste(logo, (logo_x, logo_y), mask=mask)
            draw.ellipse(
                [(logo_x, logo_y), (logo_x + logo_size[0], logo_y + logo_size[1])],
                outline=(255, 255, 255, 200),
                width=2,
            )
        except Exception:
            pass

        clean_title_text = clean_title(title)
        if len(clean_title_text) > 40:
            clean_title_text = clean_title_text[:37] + "..."

        draw.text((21, height - 54), clean_title_text, font=font_small, fill=(0, 0, 0, 150))
        draw.text((20, height - 55), clean_title_text, font=font_small, fill=(255, 255, 255, 255))

        out_buf = io.BytesIO()
        img.convert("RGB").save(out_buf, "JPEG", quality=90)
        log("[ok] картинка забрендирована")
        return out_buf.getvalue()
    except Exception as e:
        log(f"[warn] брендинг картинки не удался: {e}")
        return img_bytes


def _safe_image_url(url):
    try:
        p = urllib.parse.urlparse(url)
        if p.scheme not in ("http", "https"):
            return False
        host = (p.hostname or "").lower()
        if not host:
            return False
        if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
            return False
        ip_m = re.match(r'^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$', host)
        if ip_m:
            a, b, c, d = map(int, ip_m.groups())
            if a == 10 or a == 127 or (a == 169 and b == 254) \
                    or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31):
                return False
        return True
    except Exception:
        return False


def download_image(url, referer, attempts=2):
    if not url:
        return b""
    if not _safe_image_url(url):
        log(f"[warn] небезопасный URL картинки пропущен: {url[:80]}")
        return b""
    for n in range(1, attempts + 1):
        try:
            data = http_get(url, headers={
                "User-Agent": STEAM_UA,
                "Referer": referer or "https://www.google.com/",
            })
            if len(data) < 2000:
                log(f"[warn] картинка подозрительно мала ({len(data)} байт) — попытка {n}/{attempts}")
            else:
                return data
        except Exception as e:
            log(f"[warn] картинка не скачалась (попытка {n}/{attempts}): {e}")
        if n < attempts:
            time.sleep(3)
    return b""


def save_cover(img_bytes, post_id):
    if not img_bytes:
        return ""
    try:
        os.makedirs(COVERS_DIR, exist_ok=True)
        fname = f"{post_id}.jpg"
        path = os.path.join(COVERS_DIR, fname)
        with open(path, "wb") as f:
            f.write(img_bytes)
        return f"covers/{fname}"
    except Exception as e:
        log(f"[warn] обложка не сохранена: {e}")
        return ""


def cleanup_orphan_covers(db):
    try:
        cur = db.conn.cursor()
        cur.execute(
            "SELECT cover_file FROM published_posts "
            "WHERE cover_file IS NOT NULL AND cover_file != ''"
        )
        keep = {os.path.basename(r[0]) for r in cur.fetchall() if r[0]}
        if not os.path.isdir(COVERS_DIR):
            return
        removed = 0
        for fn in os.listdir(COVERS_DIR):
            if not fn.lower().endswith((".jpg", ".jpeg", ".png")):
                continue
            if fn not in keep:
                try:
                    os.remove(os.path.join(COVERS_DIR, fn))
                    removed += 1
                except Exception:
                    pass
        if removed:
            log(f"[ok] удалено старых обложек: {removed}")
    except Exception as e:
        log(f"[warn] cleanup_orphan_covers: {e}")


def build_multipart(field, filename, data):
    boundary = "vkbot" + str(time.time_ns())
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: image/jpeg\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return body, boundary


def _upload_photo_via_messages(token, group_id, image):
    gid = int(group_id)
    resp = None
    last_err = None
    for params in ({"group_id": gid}, {"peer_id": gid}):
        try:
            resp = vk_api("photos.getMessagesUploadServer", token, **params)
            break
        except Exception as e:
            last_err = e
    if not resp:
        raise last_err or RuntimeError("getMessagesUploadServer не вернул upload_url")

    body, boundary = build_multipart("photo", "cover.jpg", image)
    req = urllib.request.Request(resp["upload_url"], data=body, headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "User-Agent": UA,
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        up = json.loads(r.read())

    if "error" in up:
        raise RuntimeError(f"upload server error: {up['error']}")
    if not up.get("photo") or not up.get("hash"):
        raise RuntimeError(f"upload server вернул неполные данные: {up}")

    saved = vk_api(
        "photos.saveMessagesPhoto", token,
        server=up["server"], photo=up["photo"], hash=up["hash"]
    )
    if saved:
        p = saved[0]
        return f"photo{p['owner_id']}_{p['id']}"
    raise RuntimeError("saveMessagesPhoto вернул пустой список")


GROUP_ALBUM_FILE = "group_album_id.txt"
_group_album_cache = None


def get_group_album_id(token, group_id):
    """Возвращает ID фотоальбома 'Bot Covers' в сообществе (создаёт при необходимости)."""
    global _group_album_cache
    if _group_album_cache:
        return _group_album_cache

    if os.path.exists(GROUP_ALBUM_FILE):
        try:
            with open(GROUP_ALBUM_FILE, encoding="utf-8") as f:
                raw = f.read().strip()
            if raw.isdigit():
                _group_album_cache = int(raw)
                return _group_album_cache
        except Exception:
            pass

    # попробуем найти существующий альбом
    try:
        res = vk_api("photos.getAlbums", token, group_id=int(group_id), album_ids="")
        items = []
        if isinstance(res, dict):
            items = res.get("items") or []
        elif isinstance(res, list):
            items = res
        for a in items:
            if (a.get("title") or "").strip().lower() == "bot covers":
                aid = a.get("id")
                if aid:
                    _group_album_cache = int(aid)
                    try:
                        with open(GROUP_ALBUM_FILE, "w", encoding="utf-8") as f:
                            f.write(str(aid))
                    except Exception:
                        pass
                    return _group_album_cache
    except Exception as e:
        log(f"[warn] photos.getAlbums: {e}")

    # создадим новый альбом
    try:
        created = vk_api("photos.createAlbum", token,
                         group_id=int(group_id),
                         title="Bot Covers")
        aid = created.get("id") if isinstance(created, dict) else None
        if aid:
            _group_album_cache = int(aid)
            try:
                with open(GROUP_ALBUM_FILE, "w", encoding="utf-8") as f:
                    f.write(str(aid))
            except Exception:
                pass
            log(f"[ok] создан альбом 'Bot Covers' (id={aid})")
            return _group_album_cache
    except Exception as e:
        log(f"[warn] photos.createAlbum: {e}")

    return None


def _upload_wall_once(token, group_id, image):
    resp = vk_api("photos.getWallUploadServer", token, group_id=int(group_id))
    upload_url = resp.get("upload_url")
    if not upload_url:
        raise RuntimeError("getWallUploadServer не вернул upload_url")

    body, boundary = build_multipart("photo", "cover.jpg", image)
    req = urllib.request.Request(upload_url, data=body, headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "User-Agent": UA,
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        up = json.loads(r.read())

    if "error" in up:
        raise RuntimeError(f"upload server error: {up['error']}")

    photo = up.get("photo")
    hash_ = up.get("hash")
    if (not photo) or str(photo).strip() in ("", "[]", "null") or not hash_:
        raise RuntimeError(f"upload server: пустые photo/hash: {up}")

    saved = vk_api("photos.saveWallPhoto", token, group_id=int(group_id),
                   server=up.get("server"), photo=photo, hash=hash_)
    if not saved:
        raise RuntimeError("saveWallPhoto вернул пустой список")

    p = saved[0]
    return f"photo{p['owner_id']}_{p['id']}"


def _upload_via_group_album(token, group_id, image):
    album_id = get_group_album_id(token, group_id)
    if not album_id:
        raise RuntimeError("не удалось получить album_id")

    resp = vk_api("photos.getUploadServer", token,
                  group_id=int(group_id), album_id=int(album_id))
    upload_url = resp.get("upload_url")
    if not upload_url:
        raise RuntimeError("getUploadServer не вернул upload_url")

    body, boundary = build_multipart("file", "cover.jpg", image)
    req = urllib.request.Request(upload_url, data=body, headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "User-Agent": UA,
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        up = json.loads(r.read())

    if "error" in up:
        raise RuntimeError(f"album upload server error: {up['error']}")

    photos_list = up.get("photos_list")
    hash_ = up.get("hash")
    server = up.get("server")
    aid = up.get("aid") or album_id
    if not photos_list or not hash_ or not server:
        raise RuntimeError(f"album upload server неполные данные: {up}")

    saved = vk_api("photos.save", token,
                   group_id=int(group_id),
                   album_id=int(aid),
                   server=server,
                   photos_list=photos_list,
                   hash=hash_)
    if not saved:
        raise RuntimeError("photos.save вернул пустой список")

    p = saved[0]
    return f"photo{p['owner_id']}_{p['id']}"


def upload_photo(token, group_id, image, fallback_token=""):
    tokens = []
    for t in (token, fallback_token):
        if t and t not in tokens:
            tokens.append(t)

    if not tokens:
        log("[warn] нет подходящего токена для загрузки фото")
        return ""

    # 1) wall-загрузка с ретраями (VK иногда возвращает пустой photo / код 10)
    for t in tokens:
        for attempt in (1, 2, 3):
            try:
                att = _upload_wall_once(t, group_id, image)
                log(f"[ok] картинка загружена (wall): {att}")
                return att
            except Exception as e:
                log(f"[warn] wall-загрузка не удалась (токен {t[:6]}..., попытка {attempt}/3): {e}")
                if attempt < 3:
                    time.sleep(1.5 * attempt)

    # 2) fallback: альбом сообщества (фото из альбома можно крепить к стене)
    for t in tokens:
        try:
            att = _upload_via_group_album(t, group_id, image)
            log(f"[ok] картинка загружена (album): {att}")
            return att
        except Exception as e:
            log(f"[warn] album-загрузка не удалась (токен {t[:6]}...): {e}")

    log("[warn] не удалось загрузить картинку ни на стену, ни в альбом — пост выйдет без фото")
    return ""


# ============================ VK API ============================

_vk_last_call = 0.0


def vk_api(method, token, max_attempts=3, **params):
    global _vk_last_call
    params["access_token"] = token
    params["v"] = VK_API_VERSION

    for attempt in range(1, max_attempts + 1):
        try:
            now = time.time()
            wait = 0.34 - (now - _vk_last_call)
            if wait > 0:
                time.sleep(wait)
            _vk_last_call = time.time()
        except Exception:
            pass

        req = urllib.request.Request(
            "https://api.vk.com/method/" + method,
            data=urllib.parse.urlencode(params).encode(),
            headers={"User-Agent": UA},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                resp = json.loads(r.read())
            if "error" in resp:
                err = resp["error"]
                err_code = err.get("error_code")
                err_msg = err.get("error_msg", str(err))
                if err_code in (6, 10) and attempt < max_attempts:
                    log(f"[warn] VK API {method}: {err_msg} (код {err_code}) — повтор {attempt}/{max_attempts}")
                    time.sleep(2 ** attempt)
                    continue
                raise RuntimeError(err_msg)
            return resp["response"]
        except (urllib.error.URLError, TimeoutError) as e:
            if method == "wall.post" and "timed out" in str(e).lower():
                log(f"[warn] VK API {method}: таймаут — пост мог выйти, повтор опасен")
                raise
            if attempt < max_attempts:
                log(f"[warn] VK API {method}: сбой сети ({e}) — повтор {attempt}/{max_attempts}")
                time.sleep(2 ** attempt)
                continue
            raise
    raise RuntimeError(f"VK API {method}: исчерпаны все попытки")


def create_vk_poll(token, group_id, question, answers):
    try:
        resp = vk_api("polls.create", token,
                      owner_id=-int(group_id),
                      question=question,
                      answers=json.dumps(list(answers), ensure_ascii=False, separators=(",", ":")),
                      is_anonymous=1)
        poll_id = resp["id"]
        return f"poll-{group_id}_{poll_id}"
    except Exception as e:
        log(f"[warn] Не удалось создать опрос: {e}")
        return ""


# ============================ Telegram escape ============================

def _tg_escape(text):
    if not text:
        return ""
    parts = re.split(r"(</?b>)", text)
    return "".join(
        p if p in ("<b>", "</b>") else html.escape(p, quote=False)
        for p in parts
    )


# ============================ Дедлайн и заголовок ============================

MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня",
              "июля", "августа", "сентября", "октября", "ноября", "декабря"]

MONTHS_RU = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4,
    "мая": 5, "мае": 5, "май": 5,
    "июн": 6, "июл": 7, "август": 8, "сентябр": 9,
    "октябр": 10, "ноябр": 11, "декабр": 12,
}
MONTHS_EN = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_RE = re.compile(r'(\d{1,2})\s+([а-яё]+)(?:\s+(\d{4}))?', re.I)
_ISO_RE = re.compile(r'(\d{4})-(\d{2})-(\d{2})')
_EN_MONTH_RE1 = re.compile(r'\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:,?\s*(\d{4}))?\b')
_EN_MONTH_RE2 = re.compile(r'\b(\d{1,2})\s+([A-Za-z]{3,9})\.?(?:,?\s*(\d{4}))?\b')


def extract_deadline(text):
    if not text:
        return ""
    today = datetime.now(ZoneInfo(SCHEDULE_TZ)).date()
    candidates = list()

    for m in _ISO_RE.finditer(text):
        try:
            candidates.append(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            continue

    for m in _MONTH_RE.finditer(text):
        mon = None
        stem = m.group(2).lower()
        for s, num in MONTHS_RU.items():
            if stem.startswith(s):
                mon = num
                break
        if mon is None:
            continue
        d = int(m.group(1))
        if not 1 <= d <= 31:
            continue
        year = int(m.group(3)) if m.group(3) else today.year
        try:
            dt = date(year, mon, d)
        except ValueError:
            continue
        if dt < today and m.group(3) is None:
            try:
                dt = date(today.year + 1, mon, d)
            except ValueError:
                continue
        candidates.append(dt)

    for rx, month_group, day_group, year_group in (
        (_EN_MONTH_RE1, 1, 2, 3),
        (_EN_MONTH_RE2, 2, 1, 3),
    ):
        for m in rx.finditer(text):
            stem = m.group(month_group).lower()[:3]
            mon = MONTHS_EN.get(stem)
            if not mon:
                continue
            d = int(m.group(day_group))
            if not 1 <= d <= 31:
                continue
            year = int(m.group(year_group)) if m.group(year_group) else today.year
            try:
                dt = date(year, mon, d)
            except ValueError:
                continue
            if dt < today and m.group(year_group) is None:
                try:
                    dt = date(today.year + 1, mon, d)
                except ValueError:
                    continue
            candidates.append(dt)

    future = [d for d in candidates if today <= d <= today + timedelta(days=60)]
    if not future:
        return ""
    dt = min(future)
    return f"\u23F3 Успей до {dt.day} {MONTHS_GEN[dt.month - 1]}"


def item_deadline(it):
    if not isinstance(it, dict):
        return ""
    ed = it.get("end_date")
    if ed and str(ed).strip().upper() not in ("N/A", "NONE", ""):
        dl = extract_deadline(str(ed))
        if dl:
            return dl
    return extract_deadline(f"{it.get('title', '')} {it.get('summary', '')}")


PLATFORM_PREFIX_RE = re.compile(
    r'^(?P<store>Apple App Store|Google Play|Epic Mobile|Epic Games Store|Epic Games|'
    r'Steam|GOG|Humble)\s*\((?P<plat>[^)]*)\)\s*[-\u2013\u2014]\s*(?P<name>.+)$',
    re.I)


def clean_title(raw):
    m = PLATFORM_PREFIX_RE.match(raw.strip())
    if not m:
        return raw
    name = m.group("name").strip()
    plat = m.group("plat").strip()
    if not name:
        return raw
    low = plat.lower()
    if low in ("game, pc", "game", "pc", "games, pc", ""):
        return name
    if "ios" in low:
        return f"{name} (iOS)"
    if "android" in low:
        return f"{name} (Android)"
    if plat:
        return f"{name} ({plat})"
    return name


# ============================ Пост ============================

def is_free_weekend(item):
    text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
    return any(m in text for m in FREE_WEEKEND_MARKERS)


def is_epic_mystery(item):
    text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
    return any(m in text for m in MYSTERY_MARKERS)


def build_mystery_post(rubric, item):
    e = EMOJI.get(rubric, "\U0001F381")
    return TEMPLATE_MYSTERY.format(
        emoji=e, rubric=rubric, mystery_body=MYSTERY_BODY,
        link=(item.get("link") or EPIC_FREE_GAMES_URL),
    )


def _format_item_links(it):
    main = (it.get("link") or "").strip()
    all_links = [u.strip() for u in (it.get("all_links") or []) if u and u.strip()]

    parts = []
    if main:
        parts.append(main)

    if all_links:
        numbered = [f"{i}. {u}" for i, u in enumerate(all_links, 1)]
        parts.append("\n".join(numbered))

    return "\n\n".join(parts)


def build_giveaway_post(rubric, items):
    count = len(items)
    weekend = any(is_free_weekend(it) for it in items)
    cta = CTA_WEEKEND_TEXT if weekend else random.choice(CTA_TEXTS)
    hashtags = rubric_hashtag(rubric)

    if count == 1:
        it = items[0]
        title = clean_title(it['title'])
        summary = it['summary']
        link = _format_item_links(it)
        dl = item_deadline(it)
        deadline_block = f"\n{dl}" if dl else ""
        return TEMPLATE_GIVEAWAY_SINGLE.format(
            rubric=rubric, title=title, summary=summary, link=link,
            deadline_block=deadline_block, cta=cta, hashtags=hashtags
        )
    else:
        item_blocks = []
        for it in items:
            title = clean_title(it['title'])
            summary = it['summary']
            link = _format_item_links(it)
            dl = item_deadline(it)
            deadline = f"\n{dl}" if dl else ""
            block = TEMPLATE_GIVEAWAY_ITEM.format(
                title=title, summary=summary, link=link, deadline=deadline
            )
            item_blocks.append(block)

        items_text = "\n\n".join(item_blocks)
        return TEMPLATE_GIVEAWAY_MULTI.format(
            count=count, rubric=rubric, items=items_text, cta=cta, hashtags=hashtags
        )


def build_deal_post(rubric, deal):
    cta = random.choice(CTA_TEXTS)
    lowest_badge = (
        "🔥 <b>ИСТОРИЧЕСКИЙ МИНИМУМ!</b> 🔥\n"
        if deal.get("is_lowest") else ""
    )

    prices = "\n".join(
        [f"  • {label}: {price_str}"
         for label, price_str in deal["discount"].items()]
    )

    rating_str = ""
    rating = deal.get("rating")
    if rating:
        desc, pct, _n = rating
        if desc and pct is not None:
            rating_str = f"{desc} ({pct}%)"
        elif desc:
            rating_str = desc

    rating_block = (
        f"⭐ <b>Отзывы:</b> {rating_str}\n\n"
        if rating_str else ""
    )

    dl = item_deadline(deal)
    deadline_block = f"{dl}\n\n" if dl else ""
    hashtags = rubric_hashtag(rubric)

    return TEMPLATE_DEAL.format(
        rubric=rubric, title=deal['title'], lowest_badge=lowest_badge,
        prices=prices, rating_block=rating_block,
        deadline_block=deadline_block,
        link=deal['link'], cta=cta, hashtags=hashtags
    )


def build_post(rubric, item):
    if "discount" in item or "pct" in item:
        return build_deal_post(rubric, item)
    return build_giveaway_post(rubric, [item])


def vk_post(token, group_id, message, attachments="", publish_date=None):
    params = {
        "owner_id": -int(group_id),
        "from_group": 1,
        "message": message,
    }
    if attachments:
        params["attachments"] = attachments
    if publish_date is not None:
        params["publish_date"] = int(publish_date.timestamp())
    resp = vk_api("wall.post", token, **params)
    return resp["post_id"]


def publish(token, group_id, text, link="", photo_att="", poll_att="",
            publish_date=None, user_token=""):
    vk_text = text.replace("<b>", "").replace("</b>", "")

    attachments = []
    if photo_att:
        attachments.append(photo_att)
    if poll_att:
        attachments.append(poll_att)

    att_str = ",".join(attachments)

    def _try_post(use_token, attach):
        try:
            pid = vk_post(use_token, group_id, vk_text, attach, publish_date=publish_date)
            return pid, publish_date is not None
        except Exception as e:
            if publish_date is not None and "Method is not available" not in str(e):
                log(f"[warn] ВК отклонил отложку ({e}) — публикую сразу!")
                pid = vk_post(use_token, group_id, vk_text, attach)
                return pid, False
            raise e

    try:
        return _try_post(token, att_str)
    except Exception as e:
        log(f"[warn] Ошибка с токеном сообщества ({e}) — пробую с user_token...")
        try:
            return _try_post(user_token or token, att_str)
        except Exception as e2:
            log(f"[warn] Пост с вложениями не удался: {e2} — пробую без них")

    return _try_post(token, ""), False


# ============================ Дедупликация ============================

def item_key(item):
    return item.get("key") or item.get("link") or item.get("title", "")


def normalize_title(raw):
    if not raw:
        return ""
    t = _clean_english_title(raw)
    t = clean_title(t)
    t = re.sub(r'\s*\((?:game|pc|games)[^)]*\)\s*', ' ', t, flags=re.I)
    t = re.sub(
        r'\b(?:free|giveaway|раздача|раздают|бесплатно|халява|ключ|key)\b',
        ' ', t, flags=re.I,
    )
    t = t.lower()
    t = re.sub(r'[^a-zа-яё0-9]+', ' ', t, flags=re.I)
    t = re.sub(r'\s+', ' ', t).strip()
    return t


def giveaway_title_key(item_or_title):
    if isinstance(item_or_title, dict):
        title = item_or_title.get("title", "")
    else:
        title = str(item_or_title or "")
    norm = normalize_title(title)
    if not norm or len(norm) < 2:
        return ""
    return f"giveaway_title:{norm}"


def backfill_giveaway_titles(db):
    try:
        cur = db.conn.cursor()
        cur.execute("SELECT key FROM seen WHERE key LIKE 'gamerpower:%'")
        for (k,) in cur.fetchall():
            raw = k.split(':', 1)[1] if ':' in k else k
            gt = giveaway_title_key(raw)
            if gt:
                db.add(gt)
        cur.execute("SELECT title, text FROM published_posts")
        for title, text in cur.fetchall():
            if not text:
                continue
            if '#раздача' not in text and '#халява' not in text:
                continue
            for m in re.finditer(r'<b>(.*?)</b>', text, re.S):
                gt = giveaway_title_key(m.group(1))
                if gt:
                    db.add(gt)
            if title:
                gt = giveaway_title_key(title)
                if gt:
                    db.add(gt)
    except Exception as e:
        log(f"[warn] backfill giveaway titles не удался: {e}")


def backfill_covers(seen):
    try:
        cur = seen.conn.cursor()
        cur.execute(
            "SELECT id, title, link, image_url, discount FROM published_posts "
            "WHERE cover_file IS NULL OR cover_file = ''"
        )
        rows = cur.fetchall()
    except Exception as e:
        log(f"[warn] backfill covers: {e}")
        return

    for pid, title, link, image_url, discount in rows:
        if not image_url:
            continue
        log(f"[backfill] обложка для #{pid}: {str(title)[:50]}")
        raw = download_image(image_url, link)
        if not raw:
            continue
        raw = to_jpeg(raw) or raw
        branded = brand_image(raw, title or "", discount or "")
        if not branded:
            continue
        cf = save_cover(branded, pid)
        if cf:
            seen.conn.execute(
                "UPDATE published_posts SET cover_file = ? WHERE id = ?",
                (cf, pid),
            )
            seen.conn.commit()


def update_health(post_title=None, post_source=None):
    try:
        now = datetime.now(ZoneInfo(SCHEDULE_TZ)).isoformat(timespec="seconds")
        data = dict()
        if os.path.exists(HEALTH_FILE):
            try:
                with open(HEALTH_FILE, encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                data = dict()
        data["last_run"] = now
        if post_title is not None:
            data["last_post"] = now
            data["last_post_title"] = post_title
            if post_source:
                data["last_post_source"] = post_source
        tmp = HEALTH_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, HEALTH_FILE)
    except Exception as e:
        log(f"[warn] health.json не обновлён: {e}")


def generate_weekly_digest(db, token, group_id, user_token, dry_run):
    tz = ZoneInfo(SCHEDULE_TZ)
    now = datetime.now(tz)
    if now.weekday() != 6:
        return

    digest_key = f"__sched:digest:{now:%Y-%m-%d}"
    if digest_key in db:
        return

    posts = db.get_recent_posts(100)
    week_ago = now - timedelta(days=7)

    recent = []
    for p in posts:
        try:
            dt = datetime.fromisoformat(p[4])
            if dt >= week_ago:
                recent.append(p)
        except Exception:
            pass

    if not recent:
        log("[info] Дайджест: нет постов за неделю.")
        db.add(digest_key)
        return

    top_posts = recent[:3]

    parts = [
        "📊 <b>ДАЙДЖЕСТ НЕДЕЛИ</b>", "",
        f"За эту неделю мы опубликовали {len(recent)} постов с раздачами и скидками!", "",
        "🔥 <b>Главное за неделю:</b>"
    ]

    for i, p in enumerate(top_posts, 1):
        title = p[0] or "Без названия"
        parts.append(f"{i}. {title}")

    parts.append("")
    parts.append("Спасибо, что вы с нами! ❤️")
    parts.append("#дайджест #итоги")

    text = "\n".join(parts)

    if dry_run:
        log("=" * 60)
        log("[DIGEST]")
        log(text)
        db.add(digest_key)
        return

    try:
        pid, _ = publish(token, group_id, text, "", "", "", None, user_token)
        try:
            import notify_tg
            notify_tg.send_post(_tg_escape(text))
        except Exception:
            pass

        db.add(digest_key)
        log(f"[ok] Дайджест недели опубликован (#{pid})")
    except Exception as e:
        log(f"[err] Не удалось опубликовать дайджест: {e}")


# ============================ main ============================

def main():
    dry_run = "--dry-run" in sys.argv
    token = os.environ.get("VK_TOKEN", "").strip()
    group_id = os.environ.get("VK_GROUP_ID", "").strip()
    user_token = os.environ.get("VK_USER_TOKEN", "").strip()

    if not token or not group_id:
        if not dry_run:
            log("[warn] VK_TOKEN/VK_GROUP_ID не заданы — включаю dry-run (посты только в консоль, публикация не выполняется)")
        dry_run = True

    if not dry_run:
        update_health()

    seen = SeenDB(":memory:" if dry_run else DB_FILE)
    ratings_cache = load_ratings_cache()
    translate_cache = load_translate_cache()

    if "--backfill-covers" in sys.argv:
        backfill_covers(seen)
        save_translate_cache(translate_cache)
        return

    if not dry_run:
        backfill_giveaway_titles(seen)

    queue = list()

    for d in fetch_steam_deals(STEAM_REGIONS, STEAM_MIN_DISCOUNT,
                               STEAM_MAX_PER_RUN, seen=seen, cache=ratings_cache):
        queue.append(("Скидки Steam", "deal", d))

    for d in fetch_steam_extra_deals(seen):
        queue.append(("Скидки Steam (DLC)", "deal", d))

    for d in fetch_vkplay_deals(seen):
        queue.append(("VK Play", "deal", d))

    for d in fetch_cheapshark_deals(seen):
        queue.append(("Скидки (магазины)", "deal", d))

    if not dry_run:
        save_ratings_cache(ratings_cache)

    cutoff = datetime.now(timezone.utc) - timedelta(days=ONLY_FRESH_DAYS)
    raw = list()
    run_giveaway_titles = set()

    feeds = list(FEEDS)
    if datetime.now(timezone.utc).weekday() == AMAZON_WEEKDAY:
        feeds.append(AMAZON_FEED)
        log("[info] сегодня воскресенье — проверяю и ленту Amazon (запас 3 мин)")

    def fetch_single_feed(rubric, url, tmo):
        return rubric, fetch_feed(url, timeout=tmo)

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(feeds)) as executor:
        futures = [executor.submit(fetch_single_feed, r, u, t) for r, u, t in feeds]
        for future in concurrent.futures.as_completed(futures):
            rubric, items = future.result()
            for it in items:
                key = item_key(it)
                if not key:
                    continue
                pub = it.get("published")
                if pub is not None:
                    if pub.tzinfo is None:
                        pub = pub.replace(tzinfo=timezone.utc)
                        it["published"] = pub
                    if pub < cutoff:
                        continue
                if any(w in (it["title"] + it["summary"]).lower() for w in BLOCK_WORDS):
                    continue

                if rubric == "itch.io":
                    text_lower = (it["title"] + " " + it["summary"]).lower()
                    is_giveaway = any(w in text_lower for w in [
                        "100% off", "free", "giveaway", "бесплатно",
                        "халява", "раздача", "temporarily free",
                    ])
                    if not is_giveaway:
                        continue
                    junk_words = [
                        "asset", "template", "tileset", "sfx", "soundtrack",
                        "nsfw", "adult", "18+", "game jam", "bundle",
                        "tool", "plugin", "script", "source code",
                        "texture", "3d model", "sprites", "art pack", "sprite",
                    ]
                    if any(w in text_lower for w in junk_words):
                        log(f"[skip itch.io] отсеян мусор: {it['title'][:50]}")
                        continue

                need = RUBRIC_FILTERS.get(rubric)
                if need and not any(w in it["title"].lower() for w in need):
                    continue

                if rubric == "Epic Games Store" and is_epic_mystery(it):
                    raw.append((rubric, it, key))
                    continue

                gt = giveaway_title_key(it)
                if gt and (gt in seen or gt in run_giveaway_titles):
                    log(f"[skip] дубль раздачи (title): {it.get('title', '')[:60]}")
                    continue
                if gt:
                    run_giveaway_titles.add(gt)
                raw.append((rubric, it, key))

    for it in fetch_gamerpower():
        key = item_key(it)
        pub = it.get("published")
        if pub and pub < cutoff:
            continue
        if key in seen:
            continue

        gt = giveaway_title_key(it)
        if gt and (gt in seen or gt in run_giveaway_titles):
            log(f"[skip] дубль раздачи (title, GamerPower): {it.get('title', '')[:60]}")
            continue
        if gt:
            run_giveaway_titles.add(gt)
        raw.append(("GamerPower", it, key))

    giveaways = [(r, it) for r, it, k in raw if k not in seen]

    giveaways.sort(
        key=lambda x: x[1].get("published") or datetime(1970, 1, 1, tzinfo=timezone.utc),
        reverse=True,
    )

    mysteries = [it for r, it, _k in raw
                 if r == "Epic Games Store" and is_epic_mystery(it)]
    for it in mysteries:
        pub = it.get("published")
        day = (pub.strftime("%Y-%m-%d") if pub
               else datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        mkey = f"epic-mystery:{item_key(it)}:{day}"
        if mkey not in seen:
            queue.append(("Epic Games Store", "mystery", dict(it, _mkey=mkey)))
            log("[info] обнаружена тайная раздача Epic — тизер в приоритете")

    normal_giveaways = [(r, it) for r, it in giveaways
                        if not (r == "Epic Games Store" and is_epic_mystery(it))]

    grouped = {}
    for r, it in normal_giveaways:
        grouped.setdefault(r, []).append(it)

    preferred_order = [
        "Epic Games Store", "Steam", "GOG", "Humble",
        "Amazon Prime Gaming", "itch.io", "GamerPower",
        "Халява (RU)", "PS Plus",
    ]

    def _group_sort_key(x):
        w = x.get("worth") or 0
        pub = x.get("published") or datetime(1970, 1, 1, tzinfo=timezone.utc)
        return (w, pub)

    for p in preferred_order:
        if p in grouped:
            items_to_post = sorted(grouped[p], key=_group_sort_key, reverse=True)[:5]
            queue.append((p, "giveaway_group", items_to_post))
            break

    if not queue:
        log("[ok] новых раздач и скидок нет")
        if not dry_run:
            generate_rss(seen)
            generate_weekly_digest(seen, token, group_id, user_token, dry_run)
            save_translate_cache(translate_cache)
        return

    queue.sort(key=lambda x: {"mystery": 0, "deal": 1, "giveaway_group": 2}[x[1]])

    for rubric, kind, obj in queue[:MAX_POSTS_PER_RUN + STEAM_MAX_PER_RUN + STEAM_MAX_EXTRA_PER_RUN]:
        original_keys = []

        if kind == "deal":
            if obj.get("pct", 0) >= 100:
                gt = giveaway_title_key(obj.get("title", ""))
                if gt and gt in seen:
                    log(f"[skip] 100% скидка уже была как раздача: {obj.get('title', '')[:60]}")
                    continue
            localize_deal(obj, translate_cache)
            text = build_deal_post(rubric, obj)
            key = obj["key"]
            link = obj['link']
            title_for_img = obj.get("title", "")
        elif kind == "mystery":
            text = build_mystery_post(rubric, obj)
            key = obj["_mkey"]
            link = obj.get("link", EPIC_FREE_GAMES_URL)
            title_for_img = obj.get("title", "")
        else:
            items = obj
            filtered = []
            for it in items:
                gt = giveaway_title_key(it)
                if gt and gt in seen:
                    log(f"[skip] {it.get('title', '')[:50]} уже в seen — исключаю из сборки")
                    continue
                filtered.append(it)
            if not filtered:
                log(f"[skip] группа {rubric} полностью состоит из уже опубликованного")
                continue
            items = filtered

            original_keys = [item_key(it) for it in items]
            key = f"group:{original_keys[0]}" if original_keys else f"group:{rubric}"

            if key in seen:
                log(f"[skip] группа {rubric} уже публиковалась — пропускаю ({key[:80]})")
                continue

            for it in items:
                localize_item(it, translate_cache)
            text = build_giveaway_post(rubric, items)
            link = items[0].get('link', '')
            title_for_img = items[0]['title']

        pub_slot = get_publish_slot(rubric)
        sched_key = f"__sched:{pub_slot:%Y-%m-%d}" if pub_slot is not None else ""

        if pub_slot is not None and sched_key in seen:
            log("[info] отложка на сегодня уже занята — публикую этот пост сразу")
            pub_slot = None
            sched_key = ""

        if not dry_run:
            if pub_slot is not None:
                log(f"[info] публикация в отложку на {pub_slot.strftime('%d.%m %H:%M')} МСК")
            else:
                log("[info] публикация сразу")

        if kind == "giveaway_group" and link:
            for it in items:
                l = it.get('link', '')
                if l and not any(d in l for d in STORE_DOMAINS):
                    resolved = resolve_redirect(l)
                    if any(d in resolved for d in STORE_DOMAINS):
                        it['link'] = resolved
                    else:
                        extracted = find_store_links(l)
                        if extracted:
                            it['link'] = extracted[0]
            link = items[0].get('link', '')

        if kind in ("giveaway_group", "mystery") and link:
            if not check_url_alive(link):
                log(f"[skip] {title_for_img[:40]} — битая ссылка, пропускаю пост")
                continue

        img_url = ""
        discount_text = ""
        if kind == "deal":
            pct = obj.get("pct", 0)
            discount_text = "FREE" if pct >= 100 else f"-{pct}%"
        elif kind in ("giveaway_group", "mystery"):
            discount_text = "FREE"

        img_bytes = b""
        group_photo_blobs = []
        group_photo_urls = []

        if kind == "giveaway_group" and len(items) > 1:
            for it in items:
                iu = (it.get("image_url") or "").strip()
                raw = download_image(iu, it.get("link", "")) if iu else b""
                if raw:
                    conv = to_jpeg(raw)
                    if conv:
                        raw = conv
                branded = brand_image(raw, it.get("title", ""), discount_text) if raw else b""
                if not branded:
                    branded = make_placeholder_image(it.get("title", ""), discount_text)
                if branded:
                    group_photo_blobs.append(branded)
                    group_photo_urls.append(iu)
                    if not img_bytes:
                        img_bytes = branded
                        img_url = iu

        if not img_bytes:
            img_url = (obj.get("image_url", "") if kind != "giveaway_group"
                       else items[0].get("image_url", ""))
            if not img_url and link:
                img_url = fetch_page_image(link)
            if img_url:
                img_bytes = download_image(img_url, link)
                if img_bytes:
                    converted = to_jpeg(img_bytes)
                    if converted:
                        img_bytes = converted
                    else:
                        log("[warn] картинка не конвертирована — пост без картинки")
                        img_bytes = b""
            if img_bytes:
                img_bytes = brand_image(img_bytes, title_for_img, discount_text)
            else:
                log("[info] обложка не найдена — генерирую картинку-заглушку")
                img_bytes = make_placeholder_image(title_for_img, discount_text)

        if kind == "giveaway_group":
            for it in items:
                it['link'] = shorten_url(it.get('link', ''), token)
            text = build_giveaway_post(rubric, items)
            link = items[0].get('link', '')
        elif kind == "mystery":
            link = shorten_url(link, token)
            obj['link'] = link
            text = build_mystery_post(rubric, obj)
        else:
            link = shorten_url(link, token)
            obj['link'] = link
            text = build_deal_post(rubric, obj)

        poll_att = ""
        if ENABLE_POLLS and kind == "deal" and not dry_run:
            q_title = "Берём эту игру?"
            q_answers = ["Да", "Нет", "Уже есть"]
            poll_att = create_vk_poll(user_token or token, group_id, q_title, q_answers)
            if poll_att:
                log(f"[ok] опрос прикреплен: {poll_att}")
        elif ENABLE_POLLS and kind == "giveaway_group" and not dry_run:
            poll_att = create_vk_poll(
                user_token or token, group_id,
                "Забираете что-то из подборки?", ["Да", "Нет", "Уже есть"]
            )
            if poll_att:
                log(f"[ok] опрос прикреплен: {poll_att}")

        if dry_run:
            log("=" * 60)
            log(f"[RUBRIC] {rubric} ({kind})")
            log(text)
            log(f"[ATTACH] {link if link else '(ссылки нет — пост без превью)'}")
            if img_bytes:
                if kind == "giveaway_group" and len(group_photo_blobs) > 1:
                    log(f"[IMAGE] {len(group_photo_blobs)} обложек (сетка/слайдер ВК)")
                elif img_url:
                    log(f"[IMAGE] {img_url}")
                else:
                    log("[IMAGE] заглушка")
            else:
                log("[IMAGE] (картинку найти не удалось)")
            if poll_att:
                log(f"[POLL] {poll_att}")
            if pub_slot is not None:
                log(f"[info] (dry-run) пост ушёл бы в отложку на {pub_slot.strftime('%d.%m %H:%M')} МСК")
            else:
                log("[info] (dry-run) пост вышел бы сразу")
            continue

        photo_att = ""
        if not dry_run:
            if kind == "giveaway_group" and len(group_photo_blobs) > 1:
                atts = []
                for blob in group_photo_blobs:
                    att = upload_photo(
                        user_token or token, group_id, blob,
                        fallback_token=token if user_token else "",
                    )
                    if att:
                        atts.append(att)
                if len(atts) >= 2:
                    photo_att = ",".join(atts)
                    log(f"[ok] загружено обложек для галереи: {len(atts)}")
                elif len(atts) == 1:
                    photo_att = atts[0]
                    log("[info] загружена только 1 обложка — пост с одиночным фото")
                else:
                    log("[warn] отдельные обложки не загрузились — пробую коллаж")
                    collage = make_collage_from_blobs(group_photo_blobs, discount_text)
                    if collage:
                        photo_att = upload_photo(
                            user_token or token, group_id, collage,
                            fallback_token=token if user_token else "",
                        )
                        if photo_att:
                            log("[ok] fallback: коллаж вместо сетки")

            if not photo_att and img_bytes:
                photo_att = upload_photo(
                    user_token or token,
                    group_id,
                    img_bytes,
                    fallback_token=token if user_token else "",
                )

            if not photo_att:
                log("[warn] фото не прикреплено к посту (не удалось загрузить ни обложку, ни коллаж)")

        try:
            pid, in_schedule = publish(token, group_id, text, link, photo_att, poll_att,
                                       publish_date=pub_slot, user_token=user_token)

            if kind == "giveaway_group":
                for ok in original_keys:
                    seen.add(ok)
                for it in items:
                    gt = giveaway_title_key(it)
                    if gt:
                        seen.add(gt)
            elif kind == "deal" and obj.get("pct", 0) >= 100:
                gt = giveaway_title_key(obj.get("title", ""))
                if gt:
                    seen.add(gt)

            seen.add(key)

            if pub_slot is not None and sched_key:
                seen.add(sched_key)
            update_health(post_title=title_for_img, post_source=rubric)

            cover_file = save_cover(img_bytes, pid) if img_bytes else ""
            seen.log_post(
                title=title_for_img,
                text=text,
                link=link,
                image_url=img_url,
                cover_file=cover_file,
                discount=discount_text,
            )

            if in_schedule:
                when = f" (выйдет {pub_slot.strftime('%d.%m %H:%M')} МСК)"
            else:
                when = " (запасной веткой, сразу)"
            log(f"[ok] пост #{pid} отправлен{when}: {title_for_img[:60]}")

            try:
                import inspect as _inspect
                import notify_tg

                yt_query = urllib.parse.quote_plus(f"{title_for_img} трейлер")
                yt_link = f"https://www.youtube.com/results?search_query={yt_query}"
                markup = {
                    "inline_keyboard": [
                        [{"text": "▶️ Смотреть трейлер", "url": yt_link}]
                    ]
                }
                markup_str = json.dumps(markup)

                tg_kwargs = {
                    "image_bytes": img_bytes if img_bytes else None,
                    "image_url": img_url,
                    "reply_markup": markup_str,
                }
                try:
                    sig = _inspect.signature(notify_tg.send_post)
                    if "when" in sig.parameters:
                        tg_kwargs["when"] = pub_slot
                    if "button_url" in sig.parameters:
                        tg_kwargs["button_url"] = link
                    if ("images_urls" in sig.parameters
                            and kind == "giveaway_group" and len(items) > 1):
                        urls = [
                            it.get("image_url", "") for it in items
                            if it.get("image_url")
                        ]
                        if len(urls) >= 2:
                            tg_kwargs["images_urls"] = urls
                except Exception:
                    pass
                notify_tg.send_post(_tg_escape(text), **tg_kwargs)

                if kind == "deal":
                    try:
                        notify_tg.send_poll("Берём эту игру?", ["Да", "Нет", "Уже есть"])
                    except Exception as _poll_e:
                        log(f"[tg] сбой отправки опроса: {_poll_e}")

            except Exception as _tg_e:
                log(f"[tg] сбой отправки в Telegram (не критично): {_tg_e}")

        except Exception as e:
            log(f"[err] пост не опубликован: {e}")
            log("[info] запись НЕ добавлена в БД — бот попробует снова на следующем прогоне")
            try:
                import notify_tg
                notify_tg.send_alert(f"❌ Ошибка публикации поста\n\n{title_for_img}\n\n{e}")
            except Exception:
                pass
        if POST_DELAY_SECONDS:
            time.sleep(POST_DELAY_SECONDS)

    if not dry_run:
        generate_rss(seen)
        generate_weekly_digest(seen, token, group_id, user_token, dry_run)
        save_translate_cache(translate_cache)
        cleanup_orphan_covers(seen)


if __name__ == "__main__":
    try:
        main()
    except Exception as _e:
        try:
            import notify_vk
            notify_vk.alert_crash(_e)
        except Exception:
            pass
        try:
            import notify_tg
            notify_tg.send_alert(f"🚨 БОТ УПАЛ\n\n{type(_e).__name__}: {_e}")
        except Exception:
            pass
        raise