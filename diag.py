# -*- coding: utf-8 -*-
"""
diag.py — локальная диагностика VK Giveaways Bot.
Печатает:
  1) статистику по bot.db / seen.json;
  2) расшифровку Steam specials по регионам (кто прошёл бы фильтры и почему);
  3) первые 10 записей каждой ленты с причиной пропуска.
Не для прода: запускать локально (python diag.py).
"""
import json
import os
import sqlite3
from collections import Counter
from datetime import datetime, timezone, timedelta

import vk_giveaways_bot as bot

# Детектор mystery и прочие имена в новых версиях могли переименоваться —
# diag не должен падать из-за этого, достаём аккуратно.
MYSTERY_FN = getattr(bot, "is_epic_mystery", None)
EPIC_RUBRIC = "Epic Games Store"


def section(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def diag_seen():
    section("bot.db / seen.json")
    seen = set()
    if os.path.exists("bot.db"):
        try:
            conn = sqlite3.connect("bot.db")
            cursor = conn.cursor()
            cursor.execute("SELECT key FROM seen")
            seen = set(row[0] for row in cursor.fetchall())
            conn.close()
            print("источник: bot.db")
        except Exception as e:
            print(f"bot.db не читается: {e}")
    if not seen and os.path.exists("seen.json"):
        try:
            with open("seen.json", encoding="utf-8") as f:
                seen = set(json.load(f))
            print("источник: seen.json")
        except Exception as e:
            print(f"seen.json не читается: {e}")
    if not seen:
        print("база пустая — все записи лент пройдут как новые")
        return set()
    print(f"всего ключей: {len(seen)}")
    for prefix, n in Counter(
            (k.split(":")[0] if ":" in k else "{url}") for k in seen
    ).most_common():
        print(f"  {prefix}: {n}")
    return seen


def diag_steam(seen):
    section("Steam specials (расшифровка)")
    print(f"порог скидки: {bot.STEAM_MIN_DISCOUNT}%  "
          f"(умный фильтр v5.13.15 может ужесточать порог по рейтингу)")
    if not seen:
        print("seen пуст — все игры пройдут как новые")
    # Кэш рейтингов — только чтобы показать известный рейтинг. Каскад запросов
    # из diag не запускаем: диагностика не должна долбить Steam запросами.
    cache = {}
    if os.path.exists("ratings_cache.json"):
        try:
            with open("ratings_cache.json", encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            cache = {}
    url = "https://store.steampowered.com/api/featuredcategories?cc={}&l=russian"
    for label, cc, cur in bot.STEAM_REGIONS:
        print(f"\n--- {label} ({cc}) ---")
        try:
            data = json.loads(bot.http_get(
                url.format(cc), headers={"User-Agent": bot.STEAM_UA}
            ).decode("utf-8", "ignore"))
        except Exception as e:
            print(f"  недоступно: {e}")
            continue
        items = ((data.get("specials") or {}).get("items")) or []
        print(f"  всего в specials: {len(items)}")
        for it in items:
            pct = it.get("discount_percent") or 0
            final = it.get("final_price") or 0
            orig = it.get("original_price") or 0
            title = it.get("name", "?")
            appid = it.get("id")
            reasons = []
            if final <= 0:
                reasons.append("final=0 (бесплатная — пост по ней даёт лента раздач)")
            if pct < bot.STEAM_MIN_DISCOUNT:
                reasons.append(f"скидка {pct}% ниже порога {bot.STEAM_MIN_DISCOUNT}%")
            key = f"steam:{appid}"
            legacy = f"steam:{appid}:{pct}"
            if seen and (key in seen or legacy in seen):
                reasons.append("уже публиковали (seen)")
            if appid in cache:
                r = cache[appid] if isinstance(cache[appid], dict) else {}
                reasons.append(f"рейтинг из кэша: {r.get('desc', '?')} ({r.get('pct', '?')}%)")
            price = (f"{bot.fmt_price(orig, it.get('currency', cur))} → "
                     f"{bot.fmt_price(final, it.get('currency', cur))}")
            status = ("; ".join(reasons) if reasons
                      else "ПРОШЁЛ бы фильтры → попадёт в очередь")
            print(f"  [{pct:>3}%] {title} — {price} — {status}")


def diag_feeds(seen):
    section("Ленты: первые 10 записей и причина пропуска")
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=bot.ONLY_FRESH_DAYS)
    feeds = list(bot.FEEDS)
    if now.weekday() == bot.AMAZON_WEEKDAY:
        feeds.append(bot.AMAZON_FEED)
        print("(сегодня воскресенье — лента Amazon тоже проверяется)")
    for rubric, url, tmo in feeds:
        print(f"\n--- {rubric} ---")
        try:
            items = bot.fetch_feed(url, timeout=tmo)
        except Exception as e:
            print(f"  лента недоступна: {e}")
            continue
        if not items:
            print("  лента пуста")
            continue
        need = bot.RUBRIC_FILTERS.get(rubric)
        for it in items[:10]:
            title = (it.get("title") or "?")[:70]
            key = bot.item_key(it)
            reasons = []
            if not key:
                reasons.append("нет ссылки и заголовка — нет ключа")
            elif seen and key in seen:
                reasons.append("уже в seen")
            pub = it.get("published")
            if pub is not None:
                if pub.tzinfo is None:
                    pub = pub.replace(tzinfo=timezone.utc)
                if pub < cutoff:
                    reasons.append(f"старше {bot.ONLY_FRESH_DAYS} дней")
            if any(w in ((it.get("title") or "") + (it.get("summary") or "")).lower()
                   for w in bot.BLOCK_WORDS):
                reasons.append("запрещённое слово (BLOCK_WORDS)")
            if need and not any(w in (it.get("title") or "").lower() for w in need):
                reasons.append("не проходит рубричный фильтр")
            if MYSTERY_FN is not None and rubric == EPIC_RUBRIC:
                try:
                    if MYSTERY_FN(it):
                        reasons.append("mystery-запись (тизер, а не раздача)")
                except Exception:
                    pass
            status = ("; ".join(reasons) if reasons
                      else "ПРОШЛА бы → попадёт в очередь")
            print(f"  • {title} — {status}")


def main():
    seen = diag_seen()
    diag_steam(seen)
    diag_feeds(seen)

if __name__ == "__main__":
    main()
