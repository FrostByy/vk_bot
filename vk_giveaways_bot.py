#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VK Giveaways Bot v5.13.9 — публикует бесплатные игры И скидки Steam в сообщество ВК.

Раздачи: отдельные RSS-ленты LootScraper по платформам (Epic, GOG, Humble,
Steam) + русскоязычная лента VGTimes + анонсы PlayStation Plus из рубричной
ленты блога PlayStation. У каждой ленты свой тайм-аут.
Лента Amazon Prime Gaming проверяется раз в неделю (в воскресенье) — раздачи
там обновляются ежемесячно, а файл тяжёлый: ежедневные проверки не оправданы.
Скидки: Steam в трёх регионах (Россия, Казахстан, США) — в посте сравнение цен.
Фильтр качества: игры с рейтингом отзывов ниже порога не публикуются.
Рейтинг добывается каскадом: Web API Steam → JSON-эндпоинт отзывов →
страница магазина с куками → SteamSpy (сторонний каталог).
Картинки: обложка прикрепляется к посту (Steam — по appid, раздачи — og:image
со страницы раздачи); любые форматы (в т.ч. WebP) конвертируются в JPEG.
Скачивание картинок — с браузерным UA, Referer и повторными попытками.
Статьи-источники (VGTimes, блог PlayStation) бот раскрывает и подменяет
ссылку на пост прямой ссылкой на игру в магазине; конкретная страница
игры ценнее общей витрины раздач.
seen.json при повреждении самовосстанавливается (спасение записей регуляркой).

Начиная с v5.6: пост уходит в отложку ВК и выходит в POST_HOUR:POST_MINUTE
по московскому времени — время публикации не зависит от задержек GitHub
Actions. Запасные ветки публикации (без картинки) выходят сразу.
При PUBLISH_SCHEDULED = False бот публикует сразу, как в v5.5.

Начиная с v5.7: в постах раздач — дедлайн из ленты («⏳ Успей до …»),
чистые заголовки мобильных раздач («LOK Digital (iOS)» вместо
«Apple App Store (Game, iOS) - LOK Digital») и призыв поставить лайк
в конце поста (CTA_TEXT). Скидки Steam не изменены.

Начиная с v5.8: seen.json обновляется ТОЛЬКО после подтверждённого успеха
публикации (VK API вернул post_id). При падении поста запись не помечается —
бот заберёт раздачу на следующем прогоне, и она больше не теряется навсегда
(10–11.11.2026 так была потеряна For The King 2). Отложенный пост считается
успешным, когда ВК принял его в отложку; если отложка не удалась и пост вышел
сразу запасной веткой — слот на сегодня остаётся свободным для следующего
поста. Сохранение seen.json отказоустойчиво: прежняя версия уходит в
seen.json.bak, новая пишется во временный файл и атомарно заменяет основную.
В dry-run seen.json не перезаписывается.

Начиная с v5.11: каждый опубликованный пост уходит дублем в Telegram-канал
(notify_tg.py): с картинкой — sendPhoto по URL (Telegram скачивает сам),
без картинки — sendMessage. Переменные TG_TOKEN и TG_CHAT_ID; если не заданы,
дубль тихо пропускается. Сбой Telegram никогда не влияет на публикацию в ВК.

Начиная с v5.12: бот различает раздачу навсегда и бесплатные выходные
(free weekend). Для временно бесплатных игр — шапка «БЕСПЛАТНЫЕ ВЫХОДНЫЕ»,
хештег #бесплатныевыходные и отдельный призыв (CTA_WEEKEND_TEXT); обычные
раздачи не изменены. Маркеры — FREE_WEEKEND_MARKERS (по заголовку и
описанию записи ленты). Мотивация: пост про «Ил-2 Штурмовик: Битва за
Сталинград» (free weekend) вышел с шапкой «РАЗДАЧА», хотя игра лишь
временно бесплатна.

Начиная с v5.13: обычные раздачи Epic публикуются только по четвергам
(EPIC_WEEKDAY) — они меняются раз в неделю. Лента Epic при этом читается
ежедневно: во время распродаж Epic каждый день дарит «Mystery Game»
(тайную раздачу, название скрыто до старта). Увидев mystery-запись, бот
выпускает тизер «ТАЙНАЯ РАЗДАЧА» сразу (без отложки), дедуплицирует его
по записи ленты и дате, а на время серии снимает четверговый запрет —
раскрытые игры выходят ежедневно. Приоритет очереди: тизер → скидки
Steam → раздачи.

Начиная с v5.13.1: фикс v5.13 — mystery_active теперь считается по СВЕЖИМ
записям лент, до фильтра по seen.json. Раньше после публикации первого
тизера запись выпадала из giveaways, mystery_active становился False —
и четверговый запрет включался, хотя серия ежедневных раздач ещё шла:
раскрытые игры Epic терялись до следующего четверга. Мелочи: картинка
не уходит в ВК «чужим» форматом (WebP под видом image/jpeg), ссылки,
уже ведущие в магазин, не раскрываются повторно (экономим 1–2 с на каждой
раздаче и убираем лишний 403), дедлайн ищется и в заголовке, а не только
в описании, цены форматируются без экспоненты, дата «сегодня» для дедлайна
берётся по Москве, а не по часовому поясу раннера. Ключ дедупликации Steam
теперь steam:{appid} — без привязки к проценту скидки (одна игра = один
пост, без реакции на колебания процента).

Начиная с v5.13.2: миграция seen.json. После смены схемы ключей в v5.13.1
в базе остались старые ключи steam:{appid}:{pct} — новый код (steam:{appid})
их не видел, и игра, уже опубликованная со старым ключом, при следующей
скидке ушла бы повторно. _migrate_seen() при загрузке конвертирует старые
ключи в новый формат и заодно выкидывает устаревшие __sched:* (старше
7 дней). Идемпотентно; в dry-run миграция только в памяти, файл не
перезаписывается. Плюс в fetch_steam_deals() добавлен явный лог [skip]
для игр с final=0 — раньше они фильтровались молча, и в логе «со скидкой
≥70%: 3» не сходилось с фактическим числом постов к публикации (типичный
случай: F2P-игра в specials с «discounted=true» и discount_percent=70-90%,
но final_price=0 — «скидка» на то, что и так бесплатно).

Начиная с v5.13.6: параллельные запросы. Ленты и Steam API теперь
скачиваются одновременно через ThreadPoolExecutor. Время прогона
сократилось с 5–10 секунд до времени самой медленной ленты (обычно
1–2 секунды). Это снижает риск таймаута GitHub Actions и ускоряет
реакцию на новые раздачи.

Начиная с v5.13.7: отменён четверговый запрет для Epic Games. Теперь любые
раздачи Epic (включая игры со скидкой 100%) публикуются сразу, как только
появляются в ленте. Дедупликация через seen.json защищает от повторных
постов об одной и той же игре.

Начиная с v5.13.8: добавлен кэш рейтингов Steam (ratings_cache.json).
Рейтинг игры записывается в кэш на 7 дней, что избавляет бота от
необходимости каждый день стучаться в Steam API и снижает риск
получить 403 Forbidden. Кэш коммитится в репозиторий.

Начиная с v5.13.9: добавлена проверка «жива ли раздача» (check_url_alive).
Перед публикацией бот делает быстрый HEAD-запрос по ссылке. Если сайт
отдаёт 404 (Not Found) или 410 (Gone) — раздача пропускается, чтобы
не постить битые ссылки. Если сайт отдаёт 403 (бот-защита) или таймаут —
ссылка считается живой, публикация не блокируется.

Если переменные VK_TOKEN / VK_GROUP_ID не заданы (локальный запуск),
бот автоматически переходит в режим dry-run: только печать постов в консоль,
без публикации.

Запуск: python vk_giveaways_bot.py [--dry-run]

Переменные окружения:
  VK_TOKEN       — ключ доступа сообщества (используется для wall.post)
  VK_GROUP_ID    — числовой ID сообщества (например, 123456789)
  VK_USER_TOKEN  — пользовательский токен (загрузка картинок)
  VK_ADMIN_ID    — числовой ID админа (алерты о падении, см. notify_vk.py)
  TG_TOKEN       — токен Telegram-бота от @BotFather (дубль постов, см. notify_tg.py)
  TG_CHAT_ID     — @имя_канала или числовой ID канала/чата
"""

import os
import io
import re
import sys
import json
import time
import html
import shutil
import concurrent.futures
import urllib.request
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta, date
from zoneinfo import ZoneInfo

# ============================ НАСТРОЙКИ ============================

VK_API_VERSION = "5.199"
UA = "Mozilla/5.0 (VK Giveaways Bot)"
STEAM_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
STEAM_COOKIES = ("birthtime=568022401; lastagecheckage=1-January-1988; "
                 "wants_mature_content=1")

FEEDS = [
    ("Epic Games Store", "https://feed.eikowagenknecht.com/lootscraper_epic_game.xml", 40),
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

SEEN_FILE = "seen.json"
HEALTH_FILE = "health.json"
RATINGS_FILE = "ratings_cache.json"
RATING_TTL_DAYS = 7

CTA_TEXT = "Забрал? Плюсни 👍 — так я пойму, что постить чаще."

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
MYSTERY_TAGS = "#тайнаяраздача #халява"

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
STEAM_MIN_DISCOUNT = 70
STEAM_MAX_PER_RUN = 2
STEAM_MIN_RATING = 70

BLOCK_WORDS = list()

RUBRIC_FILTERS = {
    "Халява (RU)": ["халява", "бесплатн", "раздач"],
    "PS Plus": ["playstation plus monthly games"],
}

EMOJI = {
    "Epic Games Store": "🎁",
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
}

CURRENCY_SYMBOL = {"RUB": "₽", "KZT": "₸", "USD": "$", "EUR": "€"}


# ============================ HTTP ============================

def http_get(url: str, timeout: int = 25, headers: dict = None) -> bytes:
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def check_url_alive(url: str) -> bool:
    """v5.13.9: HEAD-запрос для проверки, жива ли раздача.
    Возвращает False только если сайт явно ответил 404/410.
    При 403 (анти-бот), 405 (HEAD запрещен) или таймауте считаем, что жива."""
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
            print(f"[warn] ссылка мертва (HTTP {e.code}): {url[:80]}")
            return False
        return True
    except Exception:
        return True

# ============================ Отложка ============================

def next_publish_slot():
    tz = ZoneInfo(SCHEDULE_TZ)
    now = datetime.now(tz)
    slot = now.replace(hour=POST_HOUR, minute=POST_MINUTE, second=0, microsecond=0)
    if slot <= now + timedelta(minutes=SLOT_MARGIN_MINUTES):
        return None
    return slot

# ============================ RSS / Atom ============================

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()

def _child(el, name: str):
    name = name.lower()
    for c in el:
        if _local(c.tag) == name:
            return c
    return None

def _text(el, name: str) -> str:
    c = _child(el, name)
    return (c.text or "").strip() if c is not None else ""

def parse_feed(xml_bytes: bytes):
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

        summary = html.unescape(re.sub(r"<[^>]+>", " ", desc or "")).strip()
        summary = re.sub(r"\s+", " ", summary)[:400]

        items.append({
            "title": title,
            "link": link,
            "summary": summary,
            "published": published,
        })
    return items

def fetch_feed(url: str, attempts: int = 2, timeout: int = 40):
    for n in range(1, attempts + 1):
        try:
            items = parse_feed(http_get(url, timeout=timeout))
            print(f"[ok] лента: {url} — записей: {len(items)}")
            return items
        except Exception as e:
            print(f"[warn] лента недоступна (попытка {n}/{attempts}): {url} — {e}")
            if n < attempts:
                time.sleep(3)
    return list()

# ============================ Кэш рейтингов ============================

def load_ratings_cache() -> dict:
    if os.path.exists(RATINGS_FILE):
        try:
            with open(RATINGS_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_ratings_cache(cache: dict):
    try:
        tmp = RATINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        os.replace(tmp, RATINGS_FILE)
    except Exception as e:
        print(f"[warn] {RATINGS_FILE} не сохранён: {e}")

# ============================ Скидки Steam ============================

def fmt_price(cents: int, currency: str) -> str:
    sym = CURRENCY_SYMBOL.get(currency, currency)
    value = cents / 100
    if value == int(value):
        text = f"{int(value):,}".replace(",", " ")
    else:
        text = f"{value:,.2f}".replace(",", " ")
    return f"{text} {sym}"

def steam_header_url(appid) -> str:
    return f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/capsule_616x353.jpg"

def rating_desc_ru(pct: int) -> str:
    if pct >= 95: return "Крайне положительные"
    if pct >= 80: return "Очень положительные"
    if pct >= 70: return "В основном положительные"
    if pct >= 40: return "Смешанные"
    if pct >= 20: return "В основном отрицательные"
    return "Отрицательные"

REVIEW_TOOLTIP_RE = re.compile(
    r'data-tooltip-html="([^"<]+)<br>\s*(\d{1,3})% of the '
    r'([\d,\s\u00a0\u202f]+?) user reviews', re.I)

def _parse_rating_from_page(page: str):
    m = REVIEW_TOOLTIP_RE.search(page)
    if not m:
        return None
    pct = int(m.group(2))
    total = int(re.sub(r"[^\d]", "", m.group(3)) or 0)
    return pct, rating_desc_ru(pct), total

def _fetch_steam_rating_uncached(appid) -> tuple:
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

    print(f"[warn] отзывы не получены для {appid}: {last_err}")
    return None, "", 0

def fetch_steam_rating(appid, cache: dict) -> tuple:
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
    
    if pct is not None and cache is not None:
        cache[str(appid)] = {
            "pct": pct,
            "desc": desc,
            "total": total,
            "updated": now.isoformat(timespec="seconds")
        }
    return pct, desc, total

def fetch_steam_deals(regions, min_discount: int, limit: int, seen: set = None, cache: dict = None):
    url_tpl = "https://store.steampowered.com/api/featuredcategories?cc={}&l=russian"
    
    def fetch_region(label, cc, cur):
        try:
            data = json.loads(http_get(url_tpl.format(cc),
                                       headers={"User-Agent": STEAM_UA})
                              .decode("utf-8", "ignore"))
            return label, cur, data
        except Exception as e:
            print(f"[warn] Steam specials ({cc}) недоступны: {e}")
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
            print(f"[info] specials ({label}): всего {len(items)}, "
                  f"со скидкой ≥{min_discount}%: {len(qualifying)}")
            for it in items:
                pct = it.get("discount_percent") or 0
                if not it.get("discounted") or pct < min_discount:
                    continue
                orig = it.get("original_price") or 0
                final = it.get("final_price") or 0
                appid = it.get("id")
                if final <= 0:
                    print(f"[skip] {it.get('name', appid)}: final=0 "
                          f"(уже бесплатна — к скидкам не относится)")
                    continue
                g = games.setdefault(appid, {
                    "title": it.get("name", ""),
                    "discount": dict(),
                    "pct_max": 0,
                })
                g["discount"][label] = (
                    f"{fmt_price(orig, it.get('currency', cur))} → "
                    f"{fmt_price(final, it.get('currency', cur))} (−{pct}%)"
                )
                g["pct_max"] = max(g["pct_max"], pct)

    out = list()
    for appid, g in games.items():
        if not g["discount"]:
            continue
        key = f"steam:{appid}"
        if seen and key in seen:
            continue

        rating_pct, rating_desc, n_reviews = fetch_steam_rating(appid, cache)
        if rating_pct is not None and rating_pct < STEAM_MIN_RATING:
            print(f"[skip] {g['title']}: рейтинг {rating_pct}% — "
                  f"ниже порога {STEAM_MIN_RATING}%")
            continue
        if rating_pct is None:
            print(f"[info] {g['title']}: рейтинг не получен — публикую без проверки")
        out.append({
            "title": g["title"],
            "link": f"https://store.steampowered.com/app/{appid}/",
            "image_url": steam_header_url(appid),
            "discount": g["discount"],
            "rating": (rating_desc, rating_pct, n_reviews),
            "key": key,
            "pct": g["pct_max"],
        })
    out.sort(key=lambda d: d["pct"], reverse=True)
    out = out[:limit]
    if out:
        print(f"[ok] Steam скидок к публикации: {len(out)}")
    return out


# ============================ Картинки ============================

OG_IMAGE_RE = re.compile(
    r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', re.I)
OG_IMAGE_RE2 = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', re.I)

def fetch_page_image(page_url: str) -> str:
    try:
        page = http_get(page_url, timeout=20,
                        headers={"User-Agent": STEAM_UA,
                                 "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8"}
                        ).decode("utf-8", "ignore")
        m = OG_IMAGE_RE.search(page) or OG_IMAGE_RE2.search(page)
        if m:
            print(f"[ok] og:image найден: {m.group(1)[:90]}")
            return m.group(1)
        print("[warn] og:image на странице не найден — пост выйдет без картинки")
    except Exception as e:
        print(f"[warn] страница раздачи недоступна: {e}")
    return ""

STORE_LINK_PATTERNS = [
    r'https?://store\.epicgames\.com/[^\s"\'<>()]+',
    r'https?://store\.steampowered\.com/app/[^\s"\'<>()]+',
    r'https?://(?:www\.)?gog\.com/[^\s"\'<>()]+',
    r'https?://(?:www\.)?humblebundle\.com/(?:games|store|bundle)/[^\s"\'<>()]+',
    r'https?://store\.playstation\.com/[^\s"\'<>()]+',
]

GENERIC_STORE_LINKS = (
    "store.epicgames.com/free-games",
    "store.epicgames.com/en-US/free-games",
)

STORE_DOMAINS = (
    "store.epicgames.com", "store.steampowered.com",
    "gog.com", "humblebundle.com", "store.playstation.com",
)

def find_store_link(article_url: str) -> str:
    try:
        page = http_get(article_url, timeout=20,
                        headers={"User-Agent": STEAM_UA,
                                 "Referer": "https://www.google.com/"}
                        ).decode("utf-8", "ignore")
    except Exception as e:
        print(f"[warn] статья не открылась: {e}")
        return ""
    fallback = ""
    for pat in STORE_LINK_PATTERNS:
        for m in re.finditer(pat, page):
            url = m.group(0).rstrip('",;').replace("&amp;", "&")
            if any(g in url for g in GENERIC_STORE_LINKS):
                if not fallback:
                    fallback = url
            else:
                return url
    return fallback

def to_jpeg(data: bytes) -> bytes:
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        print(f"[ok] картинка конвертирована в JPEG ({len(buf.getvalue())} байт)")
        return buf.getvalue()
    except Exception as e:
        print(f"[warn] конвертация в JPEG не удалась: {e}")
        return b""

def download_image(url: str, referer: str, attempts: int = 2) -> bytes:
    for n in range(1, attempts + 1):
        try:
            data = http_get(url, headers={
                "User-Agent": STEAM_UA,
                "Referer": referer or "https://www.google.com/",
            })
            if len(data) < 2000:
                print(f"[warn] картинка подозрительно мала ({len(data)} байт) "
                      f"— попытка {n}/{attempts}")
            else:
                return data
        except Exception as e:
            print(f"[warn] картинка не скачалась (попытка {n}/{attempts}): {e}")
        if n < attempts:
            time.sleep(3)
    return b""

def build_multipart(field: str, filename: str, data: bytes):
    boundary = "vkbot" + str(time.time_ns())
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: image/jpeg\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return body, boundary

def upload_photo(token: str, group_id: str, image: bytes) -> str:
    try:
        resp = vk_api("photos.getWallUploadServer", token, group_id=int(group_id))
        body, boundary = build_multipart("photo", "cover.jpg", image)
        req = urllib.request.Request(resp["upload_url"], data=body, headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": UA,
        })
        with urllib.request.urlopen(req, timeout=60) as r:
            up = json.loads(r.read())
        saved = vk_api("photos.saveWallPhoto", token, group_id=int(group_id),
                       server=up["server"], photo=up["photo"], hash=up["hash"])
        if saved:
            p = saved[0]
            att = f"photo{p['owner_id']}_{p['id']}"
            print(f"[ok] картинка загружена: {att}")
            return att
        print("[warn] saveWallPhoto вернул пустой список — пост без картинки")
    except Exception as e:
        print(f"[warn] загрузка картинки не удалась: {e}")
    return ""

# ============================ VK API ============================

def vk_api(method: str, token: str, max_attempts: int = 3, **params):
    params["access_token"] = token
    params["v"] = VK_API_VERSION

    for attempt in range(1, max_attempts + 1):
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
                    print(f"[warn] VK API {method}: {err_msg} (код {err_code}) — "
                          f"повтор {attempt}/{max_attempts}")
                    time.sleep(2 ** attempt)
                    continue
                raise RuntimeError(err_msg)
            return resp["response"]
        except (urllib.error.URLError, TimeoutError) as e:
            if method == "wall.post" and "timed out" in str(e).lower():
                print(f"[warn] VK API {method}: таймаут — пост мог выйти, "
                      f"повтор опасен")
                raise
            if attempt < max_attempts:
                print(f"[warn] VK API {method}: сбой сети ({e}) — "
                      f"повтор {attempt}/{max_attempts}")
                time.sleep(2 ** attempt)
                continue
            raise
    raise RuntimeError(f"VK API {method}: исчерпаны все попытки")

# ============================ Дедлайн и заголовок ============================

MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня",
              "июля", "августа", "сентября", "октября", "ноября", "декабря"]

MONTHS_RU = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4,
    "мая": 5, "мае": 5, "май": 5,
    "июн": 6, "июл": 7, "август": 8, "сентябр": 9,
    "октябр": 10, "ноябр": 11, "декабр": 12,
}
_MONTH_RE = re.compile(r'(\d{1,2})\s+([а-яё]+)(?:\s+(\d{4}))?', re.I)
_ISO_RE = re.compile(r'(\d{4})-(\d{2})-(\d{2})')

def extract_deadline(text: str) -> str:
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

    future = [d for d in candidates if today <= d <= today + timedelta(days=60)]
    if not future:
        return ""
    dt = min(future)
    return f"\u23F3 Успей до {dt.day} {MONTHS_GEN[dt.month - 1]}"

PLATFORM_PREFIX_RE = re.compile(
    r'^(?P<store>Apple App Store|Google Play|Epic Mobile|Epic Games Store|'
    r'Steam|GOG|Humble)\s*\((?P<plat>[^)]*)\)\s*[-\u2013\u2014]\s*(?P<name>.+)$',
    re.I)

def clean_title(raw: str) -> str:
    m = PLATFORM_PREFIX_RE.match(raw.strip())
    if not m:
        return raw
    name = m.group("name").strip()
    plat = m.group("plat").strip()
    if not name:
        return raw
    low = plat.lower()
    if "ios" in low:
        return f"{name} (iOS)"
    if "android" in low:
        return f"{name} (Android)"
    if plat:
        return f"{name} ({plat})"
    return name

# ============================ Пост ============================

def is_free_weekend(item: dict) -> bool:
    text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
    return any(m in text for m in FREE_WEEKEND_MARKERS)

def is_epic_mystery(item: dict) -> bool:
    text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
    return any(m in text for m in MYSTERY_MARKERS)

def build_mystery_post(rubric: str, item: dict) -> str:
    e = EMOJI.get(rubric, "\U0001F381")
    parts = [f"{e} ТАЙНАЯ РАЗДАЧА | {rubric}", "",
             "\u25B8 Mystery Game", "",
             MYSTERY_BODY, "",
             (item.get("link") or EPIC_FREE_GAMES_URL), "",
             MYSTERY_TAGS]
    return "\n".join(parts)

def build_post(rubric: str, item: dict) -> str:
    e = EMOJI.get(rubric, "\U0001F381")
    weekend = is_free_weekend(item)
    if weekend:
        header = f"{e} БЕСПЛАТНЫЕ ВЫХОДНЫЕ | {rubric}"
        cta = CTA_WEEKEND_TEXT
        tags = "#бесплатныевыходные #халява"
    else:
        header = f"{e} РАЗДАЧА | {rubric}"
        cta = CTA_TEXT
        tags = "#раздача #халява"
    parts = [header, "", f"\u25B8 {clean_title(item['title'])}", ""]
    if rubric == "PS Plus":
        parts += ["Игры месяца доступны подписчикам PS Plus "
                  "(Essential, Extra и Premium).", ""]
    if item["summary"]:
        parts += [item["summary"][:300], ""]
    deadline = extract_deadline(
        f"{item.get('title', '')} {item.get('summary', '')}")
    if deadline:
        parts += [deadline, ""]
    parts.append(item["link"])
    parts.append("")
    if cta:
        parts += [cta, ""]
    parts.append(tags)
    return "\n".join(parts)

def build_deal_post(rubric: str, deal: dict) -> str:
    e = EMOJI.get(rubric, "\U0001F525")
    parts = [f'{e} СКИДКА | {rubric}', "", f"\u25B8 {deal['title']}", ""]
    for label, price_str in deal["discount"].items():
        parts.append(f"• {label}: {price_str}")
    rating = deal.get("rating")
    if rating:
        desc, pct, _n = rating
        if desc and pct is not None:
            parts.append(f"• Отзывы: {desc} ({pct}%)")
        elif desc:
            parts.append(f"• Отзывы: {desc}")
    parts += ["", deal["link"], "",
              "#скидка #игры"]
    return "\n".join(parts)

def vk_post(token: str, group_id: str, message: str, attachments: str = "",
            publish_date: datetime = None):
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

def publish(token: str, group_id: str, text: str, link: str = "",
            photo_att: str = "", publish_date: datetime = None) -> tuple:
    if photo_att:
        try:
            pid = vk_post(token, group_id, text, photo_att, publish_date=publish_date)
            return pid, publish_date is not None
        except Exception as e:
            print(f"[warn] пост с картинкой не удался: {e} — публикую без неё")
    if link:
        try:
            return vk_post(token, group_id, text, link), False
        except Exception as e:
            if "link_photo_sizing_rule" in str(e) or "No photo given" in str(e):
                print("[warn] ВК не дал сниппет — публикую текстом со ссылкой")
            else:
                raise
    return vk_post(token, group_id, text, ""), False

# ============================ Дедупликация ============================

def _safe_date(s: str):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None

def _migrate_seen(seen: set) -> set:
    migrated = set()
    steam_changed = 0
    for k in seen:
        if k.startswith("steam:") and k.count(":") == 2:
            parts = k.split(":")
            if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                migrated.add(f"steam:{parts[1]}")
                steam_changed += 1
                continue
        migrated.add(k)

    cutoff = datetime.now(timezone.utc).date() - timedelta(days=7)
    sched_dropped = 0
    cleaned = set()
    for k in migrated:
        if k.startswith("__sched:"):
            d = _safe_date(k[len("__sched:"):])
            if d is not None and d < cutoff:
                sched_dropped += 1
                continue
        cleaned.add(k)

    if steam_changed:
        print(f"[info] seen.json: миграция ключей Steam {steam_changed} шт. "
              f"(steam:appid:pct → steam:appid)")
    if sched_dropped:
        print(f"[info] seen.json: удалено устаревших __sched:* ключей: "
              f"{sched_dropped}")
    return cleaned

def load_seen(write_fix: bool = True) -> set:
    if os.path.exists(SEEN_FILE):
        try:
            with open(SEEN_FILE, encoding="utf-8") as f:
                return _migrate_seen(set(json.load(f)))
        except Exception as e:
            print(f"[warn] seen.json повреждён ({e}) — пробую спасти записи")
            try:
                with open(SEEN_FILE, encoding="utf-8", errors="ignore") as f:
                    raw = f.read()
                keys = set(re.findall(r'"([^"]+)"', raw))
                if keys:
                    print(f"[ok] восстановлено записей: {len(keys)}")
                    keys = _migrate_seen(keys)
                    if write_fix:
                        save_seen(keys)
                    return keys
            except Exception:
                pass
            print("[warn] спасти не удалось — начинаю с пустой базы")
    return set()

def save_seen(seen: set):
    try:
        if os.path.exists(SEEN_FILE):
            try:
                shutil.copyfile(SEEN_FILE, SEEN_FILE + ".bak")
            except Exception:
                pass
        tmp = SEEN_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(sorted(seen), f, ensure_ascii=False)
        os.replace(tmp, SEEN_FILE)
    except Exception as e:
        print(f"[warn] seen.json НЕ сохранён: {e} — отмеченные записи "
              f"появятся в очереди на следующем прогоне")

def item_key(item: dict) -> str:
    return item.get("link") or item.get("title", "")

def update_health(post_title: str = None, post_source: str = None):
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
        print(f"[warn] health.json не обновлён: {e}")


# ============================ main ============================

def main():
    dry_run = "--dry-run" in sys.argv
    token = os.environ.get("VK_TOKEN", "")
    group_id = os.environ.get("VK_GROUP_ID", "")
    user_token = os.environ.get("VK_USER_TOKEN", "")

    if not token or not group_id:
        if not dry_run:
            print("[warn] VK_TOKEN/VK_GROUP_ID не заданы — включаю dry-run "
                  "(посты только в консоль, публикация не выполняется)")
        dry_run = True

    if not dry_run:
        update_health()

    seen = load_seen(write_fix=not dry_run)
    ratings_cache = load_ratings_cache()
    
    queue = list()  # (rubric, kind, obj)

    # --- Скидки Steam в приоритете ---
    for d in fetch_steam_deals(STEAM_REGIONS, STEAM_MIN_DISCOUNT,
                               STEAM_MAX_PER_RUN, seen=seen, cache=ratings_cache):
        queue.append(("Скидки Steam", "deal", d))
        
    if not dry_run:
        save_ratings_cache(ratings_cache)

    # --- Раздачи из лент ---
    cutoff = datetime.now(timezone.utc) - timedelta(days=ONLY_FRESH_DAYS)
    raw = list()  # (rubric, item, key)

    feeds = list(FEEDS)
    if datetime.now(timezone.utc).weekday() == AMAZON_WEEKDAY:
        feeds.append(AMAZON_FEED)
        print("[info] сегодня воскресенье — проверяю и ленту Amazon (запас 3 мин)")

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
                need = RUBRIC_FILTERS.get(rubric)
                if need and not any(w in it["title"].lower() for w in need):
                    continue
                raw.append((rubric, it, key))

    giveaways = [(r, it) for r, it, k in raw if k not in seen]

    giveaways.sort(
        key=lambda x: x[1].get("published") or datetime(1970, 1, 1, tzinfo=timezone.utc),
        reverse=True)

    mysteries = [it for r, it, _k in raw
                 if r == "Epic Games Store" and is_epic_mystery(it)]
    for it in mysteries:
        pub = it.get("published")
        day = (pub.strftime("%Y-%m-%d") if pub
               else datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        mkey = f"epic-mystery:{item_key(it)}:{day}"
        if mkey not in seen:
            queue.append(("Epic Games Store", "mystery", dict(it, _mkey=mkey)))
            print("[info] обнаружена тайная раздача Epic — тизер в приоритете")

    normal_giveaways = [(r, it) for r, it in giveaways
                        if not (r == "Epic Games Store" and is_epic_mystery(it))]
    for rubric, it in normal_giveaways[:MAX_POSTS_PER_RUN]:
        queue.append((rubric, "giveaway", it))

    if not queue:
        print("[ok] новых раздач и скидок нет")
        return

    queue.sort(key=lambda x: {"mystery": 0, "deal": 1, "giveaway": 2}[x[1]])

    slot = next_publish_slot() if PUBLISH_SCHEDULED else None
    sched_key = f"__sched:{slot:%Y-%m-%d}" if slot is not None else ""
    if slot is not None and sched_key in seen:
        if not dry_run:
            print("[info] отложка на сегодня уже занята другим постом — этот выйдет сразу")
        slot = None
        sched_key = ""
    if not dry_run:
        if slot is not None:
            print(f"[info] публикация в отложку: {slot.strftime('%d.%m %H:%M')} МСК")
        else:
            print("[info] слот публикации близко или прошёл — публикую сразу")

    for rubric, kind, obj in queue[:MAX_POSTS_PER_RUN + STEAM_MAX_PER_RUN]:
        if kind == "deal":
            text = build_deal_post(rubric, obj)
            key = obj["key"]
        elif kind == "mystery":
            text = build_mystery_post(rubric, obj)
            key = obj["_mkey"]
        else:
            key = item_key(obj)
        link = obj.get("link", "")
        if kind == "mystery" and not link:
            link = EPIC_FREE_GAMES_URL

        # v5.13.9: проверка, что ссылка жива (не отдаёт 404)
        if kind in ("giveaway", "mystery") and link:
            if not check_url_alive(link):
                print(f"[skip] {obj.get('title', '')[:40]} — битая ссылка, пропускаю пост")
                continue

        if kind == "giveaway" and link \
                and not any(d in link for d in STORE_DOMAINS):
            game_link = find_store_link(link)
            if game_link:
                print(f"[ok] ссылка на игру в магазине: {game_link[:90]}")
                link = game_link
                obj = dict(obj, link=game_link)
        if kind == "giveaway":
            text = build_post(rubric, obj)

        img_url = obj.get("image_url", "")
        if not img_url and link:
            img_url = fetch_page_image(link)
        img_bytes = b""
        if img_url:
            img_bytes = download_image(img_url, link)
            if img_bytes:
                converted = to_jpeg(img_bytes)
                if converted:
                    img_bytes = converted
                else:
                    print("[warn] картинка не конвертирована — пост без картинки")
                    img_bytes = b""

        pub_slot = None if kind == "mystery" else slot

        if dry_run:
            print("=" * 60)
            print(f"[RUBRIC] {rubric} ({kind})")
            print(text)
            print(f"[ATTACH] {link if link else '(ссылки нет — пост без превью)'}")
            print(f"[IMAGE] {img_url if img_bytes else '(картинку найти не удалось)'}")
            if pub_slot is not None:
                print(f"[info] (dry-run) пост ушёл бы в отложку на {pub_slot.strftime('%d.%m %H:%M')} МСК")
            else:
                print("[info] (dry-run) пост вышел бы сразу (тизер mystery либо слот близко/занят)")
            continue

        photo_att = upload_photo(user_token or token, group_id, img_bytes) if img_bytes else ""
        try:
            pid, in_schedule = publish(token, group_id, text, link, photo_att,
                                       publish_date=pub_slot)
            seen.add(key)
            if in_schedule and sched_key:
                seen.add(sched_key)
            save_seen(seen)
            update_health(post_title=obj.get("title", ""), post_source=rubric)
            if in_schedule:
                when = f" (выйдет {pub_slot.strftime('%d.%m %H:%M')} МСК)"
            else:
                when = " (запасной веткой, сразу)"
            print(f"[ok] пост #{pid} отправлен{when}: {obj.get('title', '')[:60]}")
            try:
                import inspect as _inspect
                import notify_tg
                tg_kwargs = {"image_url": img_url}
                try:
                    sig = _inspect.signature(notify_tg.send_post)
                    if "when" in sig.parameters:
                        tg_kwargs["when"] = pub_slot
                    if "button_url" in sig.parameters:
                        tg_kwargs["button_url"] = link
                except Exception:
                    pass
                notify_tg.send_post(text, **tg_kwargs)
            except Exception as _tg_e:
                print(f"[tg] сбой отправки в Telegram (не критично): {_tg_e}")
        except Exception as e:
            print(f"[err] пост не опубликован: {e}")
            print("[info] запись НЕ добавлена в seen.json — "
                  "бот попробует снова на следующем прогоне")
            try:
                import notify_tg
                notify_tg.send_alert(f"❌ Ошибка публикации поста\n\n{obj.get('title', '')}\n\n{e}")
            except Exception:
                pass
        if POST_DELAY_SECONDS:
            time.sleep(POST_DELAY_SECONDS)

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