#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VK Giveaways Bot v5.13.2 — публикует бесплатные игры И скидки Steam в сообщество ВК.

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

MAX_POSTS_PER_RUN = 1      # один «главный» пост (раздача) за запуск
POST_DELAY_SECONDS = 0     # пауза между постами внутри запуска (при 1 посте не нужна)
ONLY_FRESH_DAYS = 14       # игнорировать записи старше N дней

SEEN_FILE = "seen.json"
HEALTH_FILE = "health.json"   # v5.13.3: см. update_health()

# --- Призыв в конце постов раздач (v5.7) ---
# Пустая строка "" = призыв не добавлять.
CTA_TEXT = "Забрал? Плюсни 👍 — так я пойму, что постить чаще."

# --- v5.12: различаем раздачу навсегда и бесплатные выходные ---
# Free weekend — игра временно бесплатна (потом снова платная); раздача —
# забирается навсегда. Шапка, хештеги и призыв для них должны быть разными.
# Маркеры ищем подстрочно в заголовке и описании записи ленты (lowercase).
# «Free to play» сюда НЕ включаем: так пишут и о навсегда бесплатных играх,
# их лучше считать обычной раздачей.
FREE_WEEKEND_MARKERS = (
    "free weekend", "freeweekend", "free week",
    "временно бесплатн", "бесплатных выходных", "бесплатные выходные",
)

# Отдельный призыв для бесплатных выходных: «Забрал?» там не к месту —
# забрать игру нельзя, она после акции снова станет платной.
CTA_WEEKEND_TEXT = "Играешь на выходных? Плюсни 👍 — так я пойму, что постить чаще."

# --- v5.13: Epic — четверги и тайные раздачи ---
# Обычные раздачи Epic меняются раз в неделю (по четвергам), поэтому вне
# четверга они не публикуются. Но во время распродаж Epic каждый день
# дарит «Mystery Game» — название держится в секрете до старта. Чтобы не
# пропустить ежедневную серию, лента Epic читается ежедневно, а тизер
# mystery-записи выходит сразу, без отложки. Пока в ленте есть mystery,
# четверговый запрет для Epic снят — раскрытые игры публикуются ежедневно.
EPIC_WEEKDAY = 3        # 0 = понедельник ... 3 = четверг
MYSTERY_MARKERS = ("mystery game",)
EPIC_FREE_GAMES_URL = "https://store.epicgames.com/en-US/free-games"

# Текст тизера тайной раздачи (вынесен из build_mystery_post, чтобы
# редактировать без правки кода)
MYSTERY_BODY = (
    "Epic держит название следующей бесплатной игры в секрете до "
    "самого старта раздачи. Как только игра раскроется — расскажем "
    "сразу: подписывайтесь, чтобы не пропустить."
)
MYSTERY_TAGS = "#тайнаяраздача #халява"

# --- Отложенная публикация (v5.6) ---
# Пост уходит в отложку ВК (wall.post с publish_date) и выходит сам в
# POST_HOUR:POST_MINUTE по московскому времени — даже если Actions проснулся
# раньше. Действия не зависят от задержек GitHub Actions.
# PUBLISH_SCHEDULED = False — публиковать сразу, как в v5.5.
POST_HOUR = 19            # час публикации по Москве
POST_MINUTE = 0           # минуты
PUBLISH_SCHEDULED = True  # False = публиковать сразу
SCHEDULE_TZ = "Europe/Moscow"
SLOT_MARGIN_MINUTES = 10  # если до слота меньше N минут (или слот прошёл) — публикуем сразу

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

# ============================ Отложка: слот публикации ============================

def next_publish_slot():
    """Ближайший слот публикации (POST_HOUR:POST_MINUTE) по московскому времени.
    Возвращает datetime с таймзоной или None, если до слота осталось меньше
    SLOT_MARGIN_MINUTES минут либо слот уже прошёл — тогда публикуем сразу.
    zoneinfo пересчитывает время корректно независимо от того, где запущен
    скрипт (UTC на GitHub, локальное время на ПК)."""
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
    """Форматирует цену в копейках/центах в человеческий вид.
    Целые значения — без дробной части и с разделителем тысяч: «1 999 ₽».
    Дробные — с двумя знаками: «19.99 $». Экспонента (как у :g на больших
    числах) не используется никогда."""
    sym = CURRENCY_SYMBOL.get(currency, currency)
    value = cents / 100
    if value == int(value):
        text = f"{int(value):,}".replace(",", " ")
    else:
        text = f"{value:,.2f}".replace(",", " ")
    return f"{text} {sym}"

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
            appid = it.get("id")
            if final <= 0:
                # v5.13.2: F2P-игра в specials с «скидкой» — публиковать
                # нечего. Раньше фильтровали молча, и в логе «со скидкой
                # ≥70%: 3» не сходилось с фактическим числом постов.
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
        # v5.13.1: ключ без привязки к pct_max — колебания процента
        # (70 → 72 → 75) больше не дают три поста про одну игру.
        # Захочется реагировать на «скидка усилилась» — верните :pct_max
        # или сделайте порог (например, +10 п.п.).
        key = f"steam:{appid}"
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

# v5.13.1: домены магазинов. Если ссылка уже ведёт в магазин — раскрывать
# статью не нужно (экономим 1–2 с на каждой раздаче LootScraper и убираем
# лишний шанс словить 403).
STORE_DOMAINS = (
    "store.epicgames.com", "store.steampowered.com",
    "gog.com", "humblebundle.com", "store.playstation.com",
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
        print("[warn] saveWallPhoto вернул пустой список — пост без картинки")
    except Exception as e:
        print(f"[warn] загрузка картинки не удалась: {e}")
    return ""

# ============================ VK API ============================

def vk_api(method: str, token: str, max_attempts: int = 3, **params):
    """Вызов метода VK API. Возвращает поле response или бросает исключение.
    v5.13.4: добавлены повторные попытки при сетевых сбоях и временных
    ошибках VK API (коды 6 и 10). wall.post не ретраится по таймауту,
    чтобы не создать дубль поста."""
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
                # 6 = Too many requests per second, 10 = Internal server error
                if err_code in (6, 10) and attempt < max_attempts:
                    print(f"[warn] VK API {method}: {err_msg} (код {err_code}) — "
                          f"повтор {attempt}/{max_attempts}")
                    time.sleep(2 ** attempt)
                    continue
                raise RuntimeError(err_msg)
            return resp["response"]
        except (urllib.error.URLError, TimeoutError) as e:
            # Для wall.post таймаут опасен: пост мог уже выйти, и повтор
            # создаст дубль на стене. Отдаём ошибку наверх — publish()
            # переключится на запасную ветку (без картинки).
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

# ============================ Дедлайн и заголовок (v5.7) ============================

# Названия месяцев в родительном падеже (для строки «⏳ Успей до 15 ноября»)
MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня",
              "июля", "августа", "сентября", "октября", "ноября", "декабря"]

# Стемы русских названий месяцев для поиска дат в тексте ленты
# («до 15 ноября», «раздача идёт до 3 мая» и т.п.). Стемы короткие, но
# осмысленные: «ма» не используем, чтобы не ловить «мастер» и прочее.
MONTHS_RU = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4,
    "мая": 5, "мае": 5, "май": 5,
    "июн": 6, "июл": 7, "август": 8, "сентябр": 9,
    "октябр": 10, "ноябр": 11, "декабр": 12,
}
# «15 ноября», «15 ноября 2027», «3-го мая»
_MONTH_RE = re.compile(r'(\d{1,2})\s+([а-яё]+)(?:\s+(\d{4}))?', re.I)
# Даты вида 2026-11-15 (LootScraper и многие ленты пишут даты в ISO)
_ISO_RE = re.compile(r'(\d{4})-(\d{2})-(\d{2})')

def extract_deadline(text: str) -> str:
    """Ищет в тексте дату окончания раздачи и возвращает строку-дедлайн:
    '⏳ Успей до 15 ноября'. Берём самую раннюю будущую дату в пределах
    60 дней; дата без года, оказавшаяся в прошлом, трактуется как
    следующий год. Ничего не нашли — возвращаем '', и строка в пост
    просто не выводится (пост не ломается).

    v5.13.1: «сегодня» считаем по Москве — на GitHub Actions системное
    время UTC, и около полуночи МСК дедлайн мог уехать на день."""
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
            # Дата без года оказалась в прошлом — скорее всего имелся в виду
            # следующий год (раздачи «до марта» уже следующего года).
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

# Заголовки мобильных раздач приходят в виде
# «Apple App Store (Game, iOS) - LOK Digital» — приводим к «LOK Digital (iOS)»
PLATFORM_PREFIX_RE = re.compile(
    r'^(?P<store>Apple App Store|Google Play|Epic Mobile|Epic Games Store|'
    r'Steam|GOG|Humble)\s*\((?P<plat>[^)]*)\)\s*[-\u2013\u2014]\s*(?P<name>.+)$',
    re.I)

def clean_title(raw: str) -> str:
    """Нормализует заголовок раздачи: убирает префикс витрины, платформу
    переносит в скобки в конце. Обычные заголовки не трогает."""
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
    """v5.12: True, если запись — про временно бесплатную игру (free weekend),
    а не про раздачу навсегда. Маркеры ищем в заголовке и описании."""
    text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
    return any(m in text for m in FREE_WEEKEND_MARKERS)

def is_epic_mystery(item: dict) -> bool:
    """v5.13: True, если запись ленты Epic — «Mystery Game»: тайная раздача,
    название игры Epic раскрывает только в момент старта."""
    text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
    return any(m in text for m in MYSTERY_MARKERS)

def build_mystery_post(rubric: str, item: dict) -> str:
    """Тизер тайной раздачи Epic: названия ещё нет — рассказываем про сам
    формат и призываем не пропустить раскрытие. Публикуется сразу,
    без отложки: тизер обязан выйти до раскрытия игры."""
    e = EMOJI.get(rubric, "\U0001F381")
    parts = [f"{e} ТАЙНАЯ РАЗДАЧА | {rubric}", "",
             "\u25B8 Mystery Game", "",
             MYSTERY_BODY, "",
             (item.get("link") or EPIC_FREE_GAMES_URL), "",
             MYSTERY_TAGS]
    return "\n".join(parts)

def build_post(rubric: str, item: dict) -> str:
    """v5.12: для free weekend — своя шапка «БЕСПЛАТНЫЕ ВЫХОДНЫЕ», свои
    хештеги и призыв; для обычных раздач всё как раньше."""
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
    # v5.13.1: дата «до …» часто стоит прямо в заголовке — ищем в обоих полях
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
    """Публикует пост. Если задан publish_date — пост уходит в отложку ВК
    и выйдет на стене ровно в это время (Unix-метка, ВК сам разрулит)."""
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
    """Публикует пост: сначала пробуем с картинкой (она может уйти в отложку),
    потом со ссылкой, в крайнем случае — просто текст. Запасные ветки
    публикуются сразу: недостоверный пост откладывать не стоит.
    Возвращает (post_id, in_schedule): in_schedule=True только тогда, когда
    пост реально принят ВК в отложку (publish_date задан и первая ветка
    удалась). Исключение наружу — только если ни одна ветка не опубликовала
    пост; по факту исключения запись в seen.json не попадает (v5.8)."""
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
    """Парсит 'YYYY-MM-DD'. Возвращает date или None. Тихо: без исключений,
    без логов — используется для мягкой чистки мусорных ключей."""
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None

def _migrate_seen(seen: set) -> set:
    """v5.13.2: приводит seen.json к актуальной схеме ключей.

    1) steam:{appid}:{pct} → steam:{appid} — после смены схемы в v5.13.1
       старые ключи перестали матчиться, и уже опубликованная игра при
       следующей скидке ушла бы на стену повторно.
    2) __sched:* старше 7 дней — выбрасываем: слоты давно прошли, ключи
       только копятся.

    Идемпотентно: повторный прогон ничего не меняет. В dry-run миграция
    выполняется в памяти, файл не перезаписывается (см. load_seen)."""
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
    """Читает seen.json; при повреждении пытается спасти записи регуляркой
    и перезаписать файл чистым JSON. Так бот не начнёт с пустой базы
    и не завалит стену повторами.
    write_fix=False (dry-run) — файл только читается, не перезаписывается:
    dry-run вообще не должен трогать seen.json (v5.8).

    v5.13.2: любое успешное чтение проходит через _migrate_seen() —
    старые ключи steam:appid:pct конвертируются в steam:appid, устаревшие
    __sched:* выкидываются. В dry-run миграция живёт только в памяти."""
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
                        save_seen(keys)  # перезаписываем файл чистой версией
                    return keys
            except Exception:
                pass
            print("[warn] спасти не удалось — начинаю с пустой базы")
    return set()

def save_seen(seen: set):
    """Сохраняет seen.json отказоустойчиво (v5.8): прежняя версия копируется
    в seen.json.bak, новая пишется во временный файл и атомарно заменяет
    основную — файл не может остаться наполовину записанным. Если записать
    не удалось, прогон не падает: записи просто не будут помечены и на
    следующем прогоне бот попробует их опубликовать заново."""
    try:
        if os.path.exists(SEEN_FILE):
            try:
                shutil.copyfile(SEEN_FILE, SEEN_FILE + ".bak")
            except Exception:
                pass  # бэкап не критичен — не мешаем основной записи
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
    """v5.13.3: обновляет health.json для health-check.py.

    last_run обновляется при каждом боевом запуске main() — по нему
    healthcheck понимает, что бот вообще не запускается (сломан cron /
    workflow / токены).

    last_post обновляется ТОЛЬКО после успешного поста (вызов с аргументами
    из main()) — по нему healthcheck понимает, что бот запускается, но
    молчит (сломались ленты / seen.json / фильтры).

    Атомарная запись через tmp + os.replace — как у seen.json, чтобы
    health.json не остался наполовину записанным. Ошибки не критичны:
    без health.json healthcheck будет молчать (safe failure mode), но
    бот продолжит работать. В dry-run не вызывается."""
    try:
        now = datetime.now(ZoneInfo(SCHEDULE_TZ)).isoformat(timespec="seconds")
        data = dict()
        if os.path.exists(HEALTH_FILE):
            try:
                with open(HEALTH_FILE, encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                data = dict()  # повреждён — пересоздадим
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

    # Нет токенов — значит запустили локально: включаем dry-run автоматически
    if not token or not group_id:
        if not dry_run:
            print("[warn] VK_TOKEN/VK_GROUP_ID не заданы — включаю dry-run "
                  "(посты только в консоль, публикация не выполняется)")
        dry_run = True

    # v5.13.3: отмечаем запуск в health.json — health-check по этому полю
    # видит, что cron/workflow жив, даже если новых постов нет.
    if not dry_run:
        update_health()

    # dry-run не трогает seen.json: восстановление после повреждения
    # откладываем до боевого прогона (v5.8)
    seen = load_seen(write_fix=not dry_run)
    queue = list()  # (rubric, kind, obj)

    # --- Скидки Steam в приоритете ---
    for d in fetch_steam_deals(STEAM_REGIONS, STEAM_MIN_DISCOUNT,
                               STEAM_MAX_PER_RUN, seen=seen):
        queue.append(("Скидки Steam", "deal", d))

    # --- Раздачи из лент ---
    cutoff = datetime.now(timezone.utc) - timedelta(days=ONLY_FRESH_DAYS)
    # v5.13.1: сначала собираем свежие записи БЕЗ фильтра по seen — по ним
    # считаем mystery_active. Раньше mystery_active вычислялся по giveaways
    # (уже отфильтрованным по seen): после публикации первого тизера запись
    # выпадала, mystery_active становился False, и четверговый запрет
    # включался, хотя серия ежедневных раздач ещё шла — раскрытые игры Epic
    # терялись до следующего четверга.
    raw = list()  # (rubric, item, key)

    # Список лент на сегодня: базовый + Amazon по воскресеньям
    feeds = list(FEEDS)
    if datetime.now(timezone.utc).weekday() == AMAZON_WEEKDAY:
        feeds.append(AMAZON_FEED)
        print("[info] сегодня воскресенье — проверяю и ленту Amazon (запас 3 мин)")

    for rubric, url, tmo in feeds:
        for it in fetch_feed(url, timeout=tmo):
            key = item_key(it)
            if not key:
                continue
            pub = it.get("published")
            if pub is not None:
                if pub.tzinfo is None:
                    # нормализуем на месте: сортировка ниже смешивает aware
                    # и naive даты иначе упадёт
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

    # --- v5.13.1: mystery_active — по свежим записям, независимо от seen ---
    mystery_active = any(r == "Epic Games Store" and is_epic_mystery(it)
                         for r, it, _k in raw)

    # --- v5.13: обычные раздачи Epic — только по четвергам ---
    # Пока в ленте есть mystery-запись (идёт серия ежедневных раздач),
    # четверговый запрет снят: раскрытые игры публикуются ежедневно.
    if raw and not mystery_active \
            and datetime.now(timezone.utc).weekday() != EPIC_WEEKDAY:
        before = len(raw)
        raw = [(r, it, k) for r, it, k in raw
               if r != "Epic Games Store" or is_epic_mystery(it)]
        if len(raw) != before:
            print("[info] сегодня не четверг — обычные раздачи Epic пропущены")

    # Фильтр по seen — ПОСЛЕ расчёта mystery_active и четвергового запрета
    giveaways = [(r, it) for r, it, k in raw if k not in seen]

    giveaways.sort(
        key=lambda x: x[1].get("published") or datetime(1970, 1, 1, tzinfo=timezone.utc),
        reverse=True)

    # Тизеры тайных раздач — из raw, а не из giveaways: уже опубликованный
    # тизер не должен скрывать остальные записи серии.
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

    # Обычные раздачи (mystery-записи уже ушли тизерами выше, не дублируем)
    normal_giveaways = [(r, it) for r, it in giveaways
                        if not (r == "Epic Games Store" and is_epic_mystery(it))]
    for rubric, it in normal_giveaways[:MAX_POSTS_PER_RUN]:
        queue.append((rubric, "giveaway", it))

    if not queue:
        print("[ok] новых раздач и скидок нет")
        return

    # Приоритет очереди: тизер тайной раздачи → скидки Steam → обычные раздачи
    queue.sort(key=lambda x: {"mystery": 0, "deal": 1, "giveaway": 2}[x[1]])

    # --- Слот отложенной публикации (v5.6) ---
    # Считаем его один раз на прогон: все посты запуска уходят в один слот.
    slot = next_publish_slot() if PUBLISH_SCHEDULED else None
    sched_key = f"__sched:{slot:%Y-%m-%d}" if slot is not None else ""
    if slot is not None and sched_key in seen:
        # Сегодня пост уже отправлен в отложку — второй пост дня выйдет сразу,
        # а не вторым постом ровно в 19:00.
        if not dry_run:
            print("[info] отложка на сегодня уже занята другим постом — этот выйдет сразу")
        slot = None
        sched_key = ""
    if not dry_run:
        if slot is not None:
            print(f"[info] публикация в отложку: {slot.strftime('%d.%m %H:%M')} МСК")
        else:
            print("[info] слот публикации близко или прошёл — публикую сразу")

    # MAX_POSTS_PER_RUN + STEAM_MAX_PER_RUN: один «главный» пост (раздача
    # или тизер) + до STEAM_MAX_PER_RUN скидок. Тизер mystery публикуется
    # сразу, скидки и раздачи — в общий слот.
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

        # --- статья → прямая ссылка на игру в магазине ---
        # v5.13.1: если ссылка уже ведёт в магазин (LootScraper), раскрывать
        # нечего — экономим запрос и убираем лишний шанс 403.
        if kind == "giveaway" and link \
                and not any(d in link for d in STORE_DOMAINS):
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
                else:
                    # v5.13.1: PIL нет / картинка битая / формат не поддержан.
                    # Не отправляем WebP под видом image/jpeg — пост без картинки.
                    print("[warn] картинка не конвертирована — пост без картинки")
                    img_bytes = b""

        # Тизер тайной раздачи обязан выйти до раскрытия — публикуем сразу,
        # без отложки (раскрытие Epic как раз в вечерний слот).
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
        # --- публикация и пометка (v5.8) ---
        # В seen.json запись попадает только после подтверждённого успеха:
        # publish вернул post_id, значит ВК принял пост (в отложку или сразу).
        # При падении — запись НЕ помечается, раздача/скидка не теряются.
        try:
            pid, in_schedule = publish(token, group_id, text, link, photo_att,
                                       publish_date=pub_slot)
            seen.add(key)
            if in_schedule and sched_key:
                seen.add(sched_key)  # слот на сегодня занят отложенным постом
            save_seen(seen)
            # v5.13.3: фиксируем успешный пост в health.json — health-check
            # увидит, что бот не просто запускается, но и публикует.
            update_health(post_title=obj.get("title", ""), post_source=rubric)
            if in_schedule:
                when = f" (выйдет {pub_slot.strftime('%d.%m %H:%M')} МСК)"
            else:
                when = " (запасной веткой, сразу)"
            print(f"[ok] пост #{pid} отправлен{when}: {obj.get('title', '')[:60]}")
            # --- дубль поста в Telegram (сбой не влияет на ВК) ---
            # notify_tg v2 понимает when (слот отложки) и button_url (кнопка
            # «Забрать игру»); старая версия — просто текст с картинкой.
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
        if POST_DELAY_SECONDS:
            time.sleep(POST_DELAY_SECONDS)

if __name__ == "__main__":
    try:
        main()
    except Exception as _e:
        # Алерт о падении — и всё равно упасть с полным логом в Actions.
        try:
            import notify_vk
            notify_vk.alert_crash(_e)
        except Exception:
            # notify_vk.py отсутствует или не смог отправить — не мешаем
            # диагностике: прогон честно получит красный крестик.
            pass
        raise