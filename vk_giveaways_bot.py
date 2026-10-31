#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VK Giveaways Bot v4.3 — публикует бесплатные игры И скидки Steam в сообщество ВК.

Раздачи: RSS/Atom-лента LootScraper (Epic, GOG, Steam, Prime Gaming, Humble,
Epic Mobile, App Store, Google Play) + русскоязычная лента VGTimes.
Скидки: Steam в трёх регионах (Россия, Казахстан, США) — в посте сравнение цен.

Посты выходят с шагом в сутки: один пост за запуск + запуск раз в день
по расписанию (см. cron в vk_giveaways.yml).

Ссылка передаётся в wall.post через attachments; если ВК не дал сниппет —
страховочный пост текстом со ссылкой.

Запуск: python vk_giveaways_bot.py [--dry-run]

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

MAX_POSTS_PER_RUN = 1      # один пост за запуск — посты идут с шагом в сутки
POST_DELAY_SECONDS = 0     # пауза между постами внутри запуска (при 1 посте не нужна)
ONLY_FRESH_DAYS = 14       # игнорировать записи старше N дней

SEEN_FILE = "seen.json"

# --- Скидки Steam ---
# Регионы: (название в посте, cc-код Steam, валюта)
# cc-код — стандартный country code: ru, kz, us; при желании легко добавить de, tr и т.д.
STEAM_REGIONS = [
    ("Россия", "ru", "RUB"),
    ("Казахстан", "kz", "KZT"),
    ("США", "us", "USD"),
]
STEAM_MIN_DISCOUNT = 60    # минимальная скидка, % (60 = от -60%)
STEAM_MAX_PER_RUN = 2      # максимум скидок Steam за один запуск

# Слова в заголовке/описании, при которых пост пропускается (lowercase)
BLOCK_WORDS = []

# Для общих новостных лент: пост публикуется, только если в заголовке
# есть одно из этих слов.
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
    "Скидки Steam": "\U0001F525",
}

CURRENCY_SYMBOL = {"RUB": "\u20BD", "KZT": "\u20B8", "USD": "$", "EUR": "\u20AC"}

# ============================ HTTP ============================

def http_get(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

# ============================ RSS / Atom ============================

def _local(tag: str) -> str:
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

# ============================ Скидки Steam ============================

def fmt_price(cents: int, currency: str) -> str:
    sym = CURRENCY_SYMBOL.get(currency, currency)
    return f"{cents / 100:g} {sym}"

def fetch_steam_deals(regions, min_discount: int, limit: int):
    """Скидки Steam по нескольким регионам. Возвращает список постов:
    для каждой игры — один пост с ценами всех регионов, где она со скидкой
    от min_discount. Русские названия берутся из региона ru."""
    url = "https://store.steampowered.com/api/featuredcategories?cc={}&l=russian"

    # appid -> {"title", "link", "discount": {название_региона: "цена → цена (−%)"},
    #          "pct_max", "id"}
    games = {}
    for label, cc, _cur in regions:
        try:
            data = json.loads(http_get(url.format(cc)).decode("utf-8", "ignore"))
        except Exception as e:
            print(f"[warn] Steam specials ({cc}) недоступны: {e}")
            continue
        items = ((data.get("specials") or {}).get("items")) or []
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
                "discount": {},
                "pct_max": 0,
            })
            if g["title"] and it.get("name"):
                g["title"] = it["name"]  # последний регион — cc=ru идёт последним? нет:
            g["discount"][label] = (
                f"{fmt_price(orig, it.get('currency', _cur))} → "
                f"{fmt_price(final, it.get('currency', _cur))} (−{pct}%)"
            )
            g["pct_max"] = max(g["pct_max"], pct)

    out = []
    for appid, g in games.items():
        if not g["discount"]:
            continue
        # ссылка: игра (app) или пакет (sub) — определяем по картинке спецпредложения
        img = ""
        out.append({
            "title": g["title"],
            "link": f"https://store.steampowered.com/app/{appid}/",
            "discount": g["discount"],
            "key": f"steam:{appid}:{g['pct_max']}",
            "pct": g["pct_max"],
        })
    out.sort(key=lambda d: d["pct"], reverse=True)
    out = out[:limit]
    if out:
        print(f"[ok] Steam скидок к публикации: {len(out)}")
    return out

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
    заголовок и картинку для сниппета."""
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

def build_deal_post(rubric: str, deal: dict) -> str:
    e = EMOJI.get(rubric, "\U0001F525")
    parts = [f'{e} СКИДКА | {rubric}', "", f"\u25B8 {deal['title']}", ""]
    for label, price_str in deal["discount"].items():
        parts.append(f"• {label}: {price_str}")
    parts += ["", deal["link"], "",
              "#\u0441\u043a\u0438\u0434\u043a\u0430 #\u0438\u0433\u0440\u044b"]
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
    queue = []  # (rubric, kind, obj)

    # --- Скидки Steam в приоритете ---
    for d in fetch_steam_deals(STEAM_REGIONS, STEAM_MIN_DISCOUNT, STEAM_MAX_PER_RUN):
        if d["key"] not in seen:
            queue.append(("Скидки Steam", "deal", d))

    # --- Раздачи из лент ---
    cutoff = datetime.now(timezone.utc) - timedelta(days=ONLY_FRESH_DAYS)
    giveaways = []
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

    for rubric, kind, obj in queue[:MAX_POSTS_PER_RUN + STEAM_MAX_PER_RUN]:
        if kind == "deal":
            text = build_deal_post(rubric, obj)
            key = obj["key"]
        else:
            text = build_post(rubric, obj)
            key = item_key(obj)
        link = obj.get("link", "")
        if dry_run:
            print("=" * 60)
            print(f"[RUBRIC] {rubric} ({kind})")
            print(text)
            print(f"[ATTACH] {link if link else '(ссылки нет — пост без превью)'}")
            continue
        try:
            pid = publish(token, group_id, text, link)
            print(f"[ok] пост #{pid} опубликован: {obj.get('title', '')[:60]}")
            seen.add(key)
            save_seen(seen)
        except Exception as e:
            print(f"[err] пост не опубликован: {e}")
        if POST_DELAY_SECONDS:
            time.sleep(POST_DELAY_SECONDS)

if __name__ == "__main__":
    main()
