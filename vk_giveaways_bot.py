#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VK Giveaways Bot v5.6 — публикует бесплатные игры И скидки Steam в сообщество ВК.

Раздачи: отдельные RSS-ленты LootScraper по платформам (Epic, GOG, Humble,
Steam) + русскоязычная лента VGTimes + анонсы PlayStation Plus из рубричной
ленты блога PlayStation. У каждой ленты свой тайм-аут.
Лента Amazon Prime Gaming проверяется раз в неделю (в воскресенье) — раздачи
там обновляются ежемесячно, а файл тяжёлый: ежедневные проверки не оправданы.
Скидки: Steam в трёх регионах (Россия, Казахстан, США) — в посте сравнение цен.
Фильтр качества: игры с рейтингом отзывов ниже порога не публикуются.
Рейтинг добывается каскадом: Web API Steam → JSON-эндпоинт отзывов →
страница магазина с куками → SteamSpy (сторонний каталог).
Картинки: обложка прикрепляется к посту (Steam — по appid, раздача — og:image
со страницы раздачи); любые форматы (в т.ч. WebP) конвертируются в JPEG.
Скачивание картинок — с браузерным UA, Referer и повторными попытками.
Статьи-источники (VGTimes, блог PlayStation) бот раскрывает и подменяет
ссылку на пост прямой ссылкой на игру в магазине; конкретная страница
игры ценнее общей витрины раздач.
seen.json при повреждении самовосстанавливается (спасение записей регуляркой).

Отложенная публикация (новое в v5.6): бот уходит в отложку ВК и выходит
на стену в POST_HOUR:POST_MINUTE по Москве (прайм-тайм). Если время
публикации прошло или осталось меньше запаса — пост выходит сразу.
Расписание запусков задаёт cron в vk_giveaways.yml.

Посты выходят с шагом в сутки: один пост за запуск + запуск два раза
в день по расписанию (см. cron в vk_giveaways.yml).

Если переменные VK_TOKEN / VK_GROUP_ID не заданы (локальный запуск),
бот автоматически переходит в режим dry-run: только печать постов в консоль,
без публикации.

Запуск: python vk_giveaways_bot.py [--dry-run]

Переменные окружения:
  VK_TOKEN       — ключ доступа сообщества (используется для wall.post)
  VK_GROUP_ID    — числовой ID сообщества (например, 123456789)
  VK_USER_TOKEN  — пользовательский токен (загрузка картинок)
"""

import os
import io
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
from zoneinfo import ZoneInfo

# ============================ НАСТРОЙКИ ============================

VK_API_VERSION = "5.199"
UA = "Mozilla/5.0 (VK Giveaways Bot)"
# Steam фильтрует «не-браузерных» клиентов: для запросов к магазину Steam
# используем реалистичный заголовок Chrome.
STEAM_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
# Куки возрастного фильтра Steam — с ними запрос выглядит как визит браузера
STEAM_COOKIES = ("birthtime=568022401; lastagecheckage=1-January-1988; "
                 "wants_mature_content=1")

# Ленты: (рубрика, адрес, тайм-аут в секундах).
FEEDS = [
    ("Epic Games Store", "https://feed.eikowagenknecht.com/lootscraper_epic_game.xml", 40),
    ("GOG", "https://feed.eikowagenknecht.com/lootscraper_gog_game.xml", 40),
    ("Humble", "https://feed.eikowagenknecht.com/lootscraper_humble_game.xml", 40),
    ("Steam", "https://feed.eikowagenknecht.com/lootscraper_steam_game.xml", 40),
    ("Халява (RU)", "https://vgtimes.ru/rss.xml", 40),
    ("PS Plus", "https://blog.playstation.com/category/ps-plus/feed/", 40),
]

# Amazon Prime Gaming проверяем раз в неделю: раздачи там обновляются
# ежемесячно, а лента тяжёлая — нет смысла мучить её каждый день.
AMAZON_FEED = ("Amazon Prime Gaming",
               "https://feed.eikowagenknecht.com/lootscraper_amazon_game.xml", 180)
AMAZON_WEEKDAY = 6  # 0 = понедельник ... 6 = воскресенье

MAX_POSTS_PER_RUN = 1      # один пост за запуск — посты идут с шагом в сутки
POST_DELAY_SECONDS = 0     # пауза между постами внутри запуска (при 1 посте не нужна)
ONLY_FRESH_DAYS = 14       # игнорировать записи старше N дней

SEEN_FILE = "seen.json"

# --- Время публикации (новое в v5.6) ---
# Пост уходит в отложку ВК (wall.post с publish_date) и выходит на стену
# в прайм-тайм. Если время уже прошло или осталось меньше запаса —
# пост публикуется сразу, ничего не теряется.
POST_HOUR = 19                 # час публикации по Москве
POST_MINUTE = 0                # минуты публикации
PUBLISH_SCHEDULED = True       # False = публиковать сразу, как раньше
SCHEDULE_MARGIN_MINUTES = 10   # если до публикации осталось меньше — сразу

# Часовой пояс Москвы. На Windows zoneinfo иногда требует пакет tzdata —
# тогда (и на всякий случай вообще) используем жёсткий UTC+3: в России
# летнего времени нет, смещение постоянное.
try:
    MSK = ZoneInfo("Europe/Moscow")
except Exception:
    MSK = timezone(timedelta(hours=3))

# --- Скидки Steam ---
# Регионы: (название в посте, cc-код Steam, валюта)
# Хотите добавить регион — допишите строку, например ("Германия", "de", "EUR")
STEAM_REGIONS = [
    ("Россия", "ru", "RUB"),
    ("Казахстан", "kz", "KZT"),
    ("США", "us", "USD"),
]
STEAM_MIN_DISCOUNT = 70    # минимальная скидка, % (поставьте 75 — если хотите строже)
STEAM_MAX_PER_RUN = 2      # максимум скидок Steam за один запуск

# --- Фильтр качества скидок ---
STEAM_MIN_RATING = 70      # минимальный % положительных отзывов (0 = без фильтра)

# Слова в заголовке/описании, при которых пост пропускается (lowercase)
BLOCK_WORDS = list()

# Для общих новостных лент: пост публикуется, только если в заголовке
# есть одно из этих слов.
RUBRIC_FILTERS = {
    "Халява (RU)": ["халява", "бесплатн", "раздач"],
    "PS Plus": ["playstation plus monthly games"],
}

EMOJI = {
    "Epic Games Store": "\U0001F381",
    "Epic Mobile (Android)": "\U0001F4F1",
    "Epic Mobile (iOS)": "\U0001F4F1",
    "GOG": "\U0001F381",
    "Humble": "\U0001F381",
    "Steam": "\U0001F381",
    "Amazon Prime Gaming": "\U0001F5C4",
    "App Store": "\U0001F4F1",
    "Google Play": "\U0001F4F1",
    "LootScraper": "\U0001F381",
    "Халява (RU)": "\U0001F381",
    "PS Plus": "\U0001F3AE",
    "Скидки Steam": "\U0001F525",
}

CURRENCY_SYMBOL = {"RUB": "\u20BD", "KZT": "\u20B8", "USD": "$", "EUR": "\u20AC"}

# ============================ HTTP ============================

def http_get(url: str, timeout: int = 25, headers: dict = None) -> bytes:
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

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
    """Читает RSS 2.0 (item) и Atom (entry). Возвращает список словарей:
    title, link, summary, published."""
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
    """Читает ленту; при сбое повторяет попытку (ленты иногда подвисают).
    Тайм-аут задаётся для каждой ленты отдельно в FEEDS."""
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

# ============================ Скидки Steam ============================

def fmt_price(cents: int, currency: str) -> str:
    sym = CURRENCY_SYMBOL.get(currency, currency)
    return f"{cents / 100:g} {sym}"

def steam_header_url(appid) -> str:
    """Обложка игры Steam в хорошем разрешении."""
    return f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/capsule_616x353.jpg"

def rating_desc_ru(pct: int) -> str:
    """Русское описание рейтинга по проценту положительных отзывов."""
    if pct >= 95: return "Крайне положительные"
    if pct >= 80: return "Очень положительные"
    if pct >= 70: return "В основном положительные"
    if pct >= 40: return "Смешанные"
    if pct >= 20: return "В основном отрицательные"
    return "Отрицательные"

# Подсказка рейтинга на странице игры, например:
# data-tooltip-html="Very Positive<br>92% of the 123,456 user reviews for this game are positive."
REVIEW_TOOLTIP_RE = re.compile(
    r'data-tooltip-html="([^"<]+)<br>\s*(\d{1,3})% of the '
    r'([\d,\s\u00a0\u202f]+?) user reviews', re.I)

def _parse_rating_from_page(page: str):
    """Ищет блок рейтинга в HTML страницы игры. Возвращает (pct, desc, total) или None."""
    m = REVIEW_TOOLTIP_RE.search(page)
    if not m:
        return None
    pct = int(m.group(2))
    total = int(re.sub(r"[^\d]", "", m.group(3)) or 0)
    return pct, rating_desc_ru(pct), total

def fetch_steam_rating(appid) -> tuple:
    """Отзывы игры: (процент положительных, описание, всего отзывов).
    При ошибке возвращает (None, '', 0) — игра проходит фильтр.
    Каскад: Web API Steam → appreviews → страница магазина → SteamSpy."""
    hdrs = {"User-Agent": STEAM_UA,
            "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,ru;q=0.8"}
    last_err = ""

    # --- 1) Web API Steam (другой домен — фильтр магазина обычно его не трогает) ---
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
                print(f"[info] {appid}: рейтинг из Web API ({pct}%)")
                return pct, rating_desc_ru(pct), total
        last_err = "review_summary пуст"
    except Exception as e:
        last_err = f"web api: {e}"
    time.sleep(1)

    # --- 2) JSON-эндпоинт отзывов на store.steampowered.com ---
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
                # Пришёл HTML — если это страница игры, рейтинг есть в подсказке
                r = _parse_rating_from_page(raw)
                if r:
                    print(f"[info] {appid}: рейтинг из HTML-ответа ({r[0]}%)")
                    return r
        except Exception as e:
            last_err = str(e)
        time.sleep(1)

    # --- 3) Страница магазина с куками возрастного фильтра ---
    try:
        page_url = f"https://store.steampowered.com/app/{appid}/?l=english"
        h = dict(hdrs)
        h["Cookie"] = STEAM_COOKIES
        h["Referer"] = "https://store.steampowered.com/"
        page = http_get(page_url, timeout=20, headers=h).decode("utf-8", "ignore")
        r = _parse_rating_from_page(page)
        if r:
            print(f"[info] {appid}: рейтинг со страницы магазина ({r[0]}%)")
            return r
        if "Welcome to Steam" in page:
            last_err = "страница = заглушка (фильтр Steam)"
        else:
            last_err = "страница без рейтинга"
    except Exception as e:
        last_err = str(e)

    # --- 4) SteamSpy — сторонний каталог с числами отзывов ---
    try:
        raw = http_get(f"https://steamspy.com/api.php?request=appdetails&appid={appid}",
                       timeout=20)
        d = json.loads(raw.decode("utf-8", "ignore"))
        pos = int(d.get("positive") or 0)
        neg = int(d.get("negative") or 0)
        total = pos + neg
        if total > 0:
            pct = round(pos / total * 100)
            print(f"[info] {appid}: рейтинг из SteamSpy ({pct}% из {total})")
            return pct, rating_desc_ru(pct), total
        last_err = "steamspy пуст"
    except Exception as e:
        last_err = f"steamspy: {e}"

    print(f"[warn] отзывы не получены для {appid}: {last_err}")
    return None, "", 0

def fetch_steam_deals(regions, min_discount: int, limit: int, seen: set = None):
    """Скидки Steam по нескольким регионам. Возвращает список постов:
    для каждой игры — один пост с ценами всех регионов, где она со скидкой
    от min_discount. Игры с низким рейтингом отсеиваются; игры, уже
    опубликованные (есть в seen), пропускаются без проверки рейтинга."""
    url = "https://store.steampowered.com/api/featuredcategories?cc={}&l=russian"

    # appid -> {"title", "discount": {регион: "цена → цена (−%)"}, "pct_max"}
    games = dict()
    for label, cc, cur in regions:
        try:
            data = json.loads(http_get(url.format(cc),
                                       headers={"User-Agent": STEAM_UA})
                              .decode("utf-8", "ignore"))
        except Exception as e:
            print(f"[warn] Steam specials ({cc}) недоступны: {e}")
            continue
        items = ((data.get("specials") or dict()).get("items")) or list()
        qualifying = [i for i in items if i.get("discounted")
                      and (i.get("discount_percent") or 0) >= min_discount]
        print(f"[info] specials ({cc}): всего {len(items)}, "
              f"со скидкой ≥{min_discount}%: {len(qualifying)}")
        for it in items:
            pct = it.get("discount_percent") or 0
            if not it.get("discounted") or pct < min_discount:
                continue
            orig = it.get("original_price") or 0
            final = it.get("final_price") or 0
            if final <= 0:
                continue  # бесплатные — к раздачам из LootScraper
            appid = it.get("id")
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
        key = f"steam:{appid}:{g['pct_max']}"
        if seen and key in seen:
            continue  # уже публиковали — рейтинг заново не запрашиваем

        # --- фильтр по рейтингу отзывов ---
        rating_pct, rating_desc, n_reviews = fetch_steam_rating(appid)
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
    """Достаёт обложку (og:image) со страницы раздачи."""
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

# Ссылки на страницы игр в магазинах — ищем их в статьях-источниках
STORE_LINK_PATTERNS = [
    r'https?://store\.epicgames\.com/[^\s"\'<>()]+',
    r'https?://store\.steampowered\.com/app/[^\s"\'<>()]+',
    r'https?://(?:www\.)?gog\.com/[^\s"\'<>()]+',
    r'https?://(?:www\.)?humblebundle\.com/(?:games|store|bundle)/[^\s"\'<>()]+',
    r'https?://store\.playstation\.com/[^\s"\'<>()]+',
]

# Общие витрины без конкретной игры — годятся только как запасной вариант
GENERIC_STORE_LINKS = (
    "store.epicgames.com/free-games",
    "store.epicgames.com/en-US/free-games",
)

def find_store_link(article_url: str) -> str:
    """Открывает статью (VGTimes, блог PlayStation) и ищет в ней ссылку
    на страницу игры в магазине. Конкретная страница игры ценнее общей
    витрины раздач: её возвращаем сразу, витрину держим в запасе.
    Если ничего не нашла — возвращает ''."""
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
    """Конвертирует картинку (например WebP) в JPEG для ВК."""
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
    """Скачивает картинку с браузерным UA, Referer и повторными попытками.
    CDN иногда отвечает 403/502 — вторая попытка часто спасает."""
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
    """Готовит multipart-тело и boundary для загрузки файла в ВК."""
    boundary = "vkbot" + str(time.time_ns())
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: image/jpeg\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return body, boundary

def upload_photo(token: str, group_id: str, image: bytes) -> str:
    """Загружает картинку на стену сообщества.
    Возвращает 'photo{owner}_{id}' для attachments или '' при неудаче."""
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
    except Exception as e:
        print(f"[warn] загрузка картинки не удалась: {e}")
    return ""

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

# ============================ Пост ============================

def build_post(rubric: str, item: dict) -> str:
    e = EMOJI.get(rubric, "\U0001F381")
    parts = [f'{e} РАЗДАЧА | {rubric}', "", f"\u25B8 {item['title']}", ""]
    if rubric == "PS Plus":
        parts += ["Игры месяца доступны подписчикам PS Plus "
                  "(Essential, Extra и Premium).", ""]
    if item["summary"]:
        parts += [item["summary"][:300], ""]
    parts.append(item["link"])
    parts.append("")
    parts.append("#\u0440\u0430\u0437\u0434\u0430\u0447\u0430 #\u0445\u0430\u043b\u044f\u0432\u0430")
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
              "#\u0441\u043a\u0438\u0434\u043a\u0430 #\u0438\u0433\u0440\u044b"]
    return "\n".join(parts)

def vk_post(token: str, group_id: str, message: str, attachments: str = "",
            publish_ts: int = None):
    """Публикует пост на стену. publish_ts — Unix-время отложки (опционально):
    пост выйдет на стену сам в указанный момент."""
    params = {
        "owner_id": -int(group_id),
        "from_group": 1,
        "message": message,
    }
    if attachments:
        params["attachments"] = attachments
    if publish_ts:
        params["publish_date"] = int(publish_ts)
    resp = vk_api("wall.post", token, **params)
    return resp["post_id"]

def publish(token: str, group_id: str, text: str, link: str = "",
            photo_att: str = "", publish_ts: int = None):
    """Публикует пост: сначала с картинкой (в отложку, если задано время),
    потом со ссылкой, в крайнем случае — просто текст.
    Запасные ветки публикуются сразу: раз что-то пошло не по плану,
    пост лучше не оставлять в отложке, а показать сейчас."""
    if photo_att:
        try:
            return vk_post(token, group_id, text, photo_att,
                           publish_ts=publish_ts), publish_ts
        except Exception as e:
            print(f"[warn] пост с картинкой не удался: {e} — публикую без неё")
    if link:
        try:
            return vk_post(token, group_id, text, link), None
        except Exception as e:
            if "link_photo_sizing_rule" in str(e) or "No photo given" in str(e):
                print("[warn] ВК не дал сниппет — публикую текстом со ссылкой")
            else:
                raise
    return vk_post(token, group_id, text, ""), None

# ============================ Дедупликация ============================

def load_seen() -> set:
    """Читает seen.json; при повреждении пытается спасти записи регуляркой
    и перезаписать файл чистым JSON. Так бот не начнёт с пустой базы
    и не завалит стену повторами."""
    if os.path.exists(SEEN_FILE):
        try:
            with open(SEEN_FILE, encoding="utf-8") as f:
                return set(json.load(f))
        except Exception as e:
            print(f"[warn] seen.json повреждён ({e}) — пробую спасти записи")
            try:
                with open(SEEN_FILE, encoding="utf-8", errors="ignore") as f:
                    raw = f.read()
                keys = set(re.findall(r'"([^"]+)"', raw))
                if keys:
                    print(f"[ok] восстановлено записей: {len(keys)}")
                    save_seen(keys)  # перезаписываем файл чистой версией
                    return keys
            except Exception:
                pass
            print("[warn] спасти не удалось — начинаю с пустой базы")
    return set()

def save_seen(seen: set):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False)

def item_key(item: dict) -> str:
    return item.get("link") or item.get("title", "")

# ============================ Расписание публикации ============================

SCHED_PREFIX = "__sched:"  # маркер «на эту дату пост уже запланирован»

def next_publish_ts():
    """Ближайшее POST_HOUR:POST_MINUTE по Москве (Unix-время) или None.
    None = публикуем сразу: время уже прошло или осталось меньше запаса —
    ВК не примет отложку в прошлое."""
    now = datetime.now(MSK)
    target = now.replace(hour=POST_HOUR, minute=POST_MINUTE,
                         second=0, microsecond=0)
    if target <= now:
        return None
    if (target - now).total_seconds() < SCHEDULE_MARGIN_MINUTES * 60:
        return None
    return int(target.timestamp())

def fmt_msk(ts: int) -> str:
    """Человекочитаемое время по Москве: '10.11 19:00 МСК'."""
    return datetime.fromtimestamp(ts, MSK).strftime("%d.%m %H:%M МСК")

def sched_marker(ts: int) -> str:
    """Маркер для seen.json: на дату слота уже запланирован пост.
    Нужен, чтобы второй прогон того же дня не втыкал второй пост в тот же слот."""
    return SCHED_PREFIX + datetime.fromtimestamp(ts, MSK).date().isoformat()

# ============================ main ============================

def main():
    dry_run = "--dry-run" in sys.argv
    token = os.environ.get("VK_TOKEN", "")
    group_id = os.environ.get("VK_GROUP_ID", "")
    user_token = os.environ.get("VK_USER_TOKEN", "")

    # Нет токенов — значит запустили локально: включаем dry-run автоматически
    if not token or not group_id:
        if not dry_run:
            print("[warn] VK_TOKEN/VK_GROUP_ID не заданы — включаю dry-run "
                  "(посты только в консоль, публикация не выполняется)")
        dry_run = True

    seen = load_seen()
    queue = list()  # (rubric, kind, obj)

    # --- Скидки Steam в приоритете ---
    for d in fetch_steam_deals(STEAM_REGIONS, STEAM_MIN_DISCOUNT,
                               STEAM_MAX_PER_RUN, seen=seen):
        queue.append(("Скидки Steam", "deal", d))

    # --- Раздачи из лент ---
    cutoff = datetime.now(timezone.utc) - timedelta(days=ONLY_FRESH_DAYS)
    giveaways = list()

    # Список лент на сегодня: базовый + Amazon по воскресеньям
    feeds = list(FEEDS)
    if datetime.now(timezone.utc).weekday() == AMAZON_WEEKDAY:
        feeds.append(AMAZON_FEED)
        print("[info] сегодня воскресенье — проверяю и ленту Amazon (запас 3 мин)")

    for rubric, url, tmo in feeds:
        for it in fetch_feed(url, timeout=tmo):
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
            giveaways.append((rubric, it))
    giveaways.sort(key=lambda x: x[1].get("published") or datetime(1970, 1, 1, tzinfo=timezone.utc),
                   reverse=True)
    for rubric, it in giveaways[:MAX_POSTS_PER_RUN]:
        queue.append((rubric, "giveaway", it))

    if not queue:
        print("[ok] новых раздач и скидок нет")
        return

    # Скидки Steam — первыми
    queue.sort(key=lambda x: 0 if x[0] == "Скидки Steam" else 1)

    # --- Отложенная публикация ---
    publish_ts = None
    if PUBLISH_SCHEDULED:
        if dry_run:
            ts = next_publish_ts()
            if ts:
                print(f"[info] (dry-run) пост ушёл бы в отложку на {fmt_msk(ts)}")
            else:
                print("[info] (dry-run) пост был бы опубликован сразу "
                      "(время публикации близко или прошло)")
        else:
            publish_ts = next_publish_ts()
            if publish_ts:
                marker = sched_marker(publish_ts)
                old = {k for k in seen if k.startswith(SCHED_PREFIX)}
                if marker in old:
                    print("[info] на сегодняшний слот пост уже запланирован — "
                          "этот опубликую сразу")
                    publish_ts = None
                else:
                    seen.difference_update(old)  # старые маркеры не копим
                    seen.add(marker)
                    print(f"[info] публикация в отложку: {fmt_msk(publish_ts)}")
            else:
                print("[info] время публикации близко или прошло — публикую сразу")

    for rubric, kind, obj in queue[:MAX_POSTS_PER_RUN + STEAM_MAX_PER_RUN]:
        if kind == "deal":
            text = build_deal_post(rubric, obj)
            key = obj["key"]
        else:
            key = item_key(obj)
        link = obj.get("link", "")

        # --- статья → прямая ссылка на игру в магазине ---
        if kind == "giveaway" and link:
            game_link = find_store_link(link)
            if game_link:
                print(f"[ok] ссылка на игру в магазине: {game_link[:90]}")
                link = game_link
                obj = dict(obj, link=game_link)
        if kind == "giveaway":
            text = build_post(rubric, obj)

        # --- картинка для поста ---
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

        if dry_run:
            print("=" * 60)
            print(f"[RUBRIC] {rubric} ({kind})")
            print(text)
            print(f"[ATTACH] {link if link else '(ссылки нет — пост без превью)'}")
            print(f"[IMAGE] {img_url if img_bytes else '(картинку найти не удалось)'}")
            continue

        photo_att = upload_photo(user_token or token, group_id, img_bytes) if img_bytes else ""
        try:
            pid, ts_used = publish(token, group_id, text, link, photo_att, publish_ts)
            if ts_used:
                print(f"[ok] пост #{pid} запланирован на {fmt_msk(ts_used)}: "
                      f"{obj.get('title', '')[:60]}")
            else:
                print(f"[ok] пост #{pid} опубликован: {obj.get('title', '')[:60]}")
            seen.add(key)
            save_seen(seen)
        except Exception as e:
            print(f"[err] пост не опубликован: {e}")
        if POST_DELAY_SECONDS:
            time.sleep(POST_DELAY_SECONDS)

if __name__ == "__main__":
    try:
        main()
    except Exception as _e:
        try:
            import notify_vk
            notify_vk.alert_crash(_e)
        except Exception as _a:
            print(f"[alert] не отправлен: {_a}")
        raise
