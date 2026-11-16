# -*- coding: utf-8 -*-
"""Диагностика VK Giveaways Bot: почему dry-run не находит раздач/скидок.

Не для прода — запускать локально, когда бот пишет «новых нет», а в лентах
есть свежие записи. Печатает:

  - статистику seen.json в разрезе префиксов ключей;
  - расшифровку Steam specials по всем регионам: final=0, in_seen (по
    старому и новому ключу), готовность к публикации;
  - первые 10 записей каждой ленты с причиной пропуска.

Запуск:
    python diag.py
"""
import json
import os
from collections import Counter
from datetime import datetime, timezone, timedelta

import vk_giveaways_bot as bot


def section(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def diag_seen():
    section("seen.json")
    if not os.path.exists(bot.SEEN_FILE):
        print("файла нет — база пустая")
        return set()
    try:
        with open(bot.SEEN_FILE, encoding="utf-8") as f:
            seen = set(json.load(f))
    except Exception as e:
        print(f"не читается: {e}")
        return set()
    print(f"всего ключей: {len(seen)}")
    for prefix, n in Counter(
            (k.split(":")[0] if ":" in k else "{url}") for k in seen
    ).most_common():
        print(f"  {prefix}: {n}")
    steam_keys = sorted(k for k in seen if k.startswith("steam:"))
    if steam_keys:
        old_fmt = [k for k in steam_keys if len(k.split(":")) == 3]
        print(f"\nSteam-ключи: {len(steam_keys)} (старого формата appid:pct: {len(old_fmt)})")
        for k in steam_keys[:15]:
            print(f"  {k}")
    return seen


def diag_steam(seen):
    section("Steam specials")
    for label, cc, cur in bot.STEAM_REGIONS:
        url = f"https://store.steampowered.com/api/featuredcategories?cc={cc}&l=russian"
        try:
            data = json.loads(bot.http_get(url,
                headers={"User-Agent": bot.STEAM_UA}).decode("utf-8", "ignore"))
        except Exception as e:
            print(f"[{cc}] ошибка: {e}")
            continue
        items = ((data.get("specials") or {}).get("items")) or []
        passed = [i for i in items if i.get("discounted")
                  and (i.get("discount_percent") or 0) >= bot.STEAM_MIN_DISCOUNT]
        print(f"\n[{cc}] items={len(items)}, qualifying(>= {bot.STEAM_MIN_DISCOUNT}%)={len(passed)}")
        for it in passed:
            appid = it.get("id")
            pct   = it.get("discount_percent")
            orig  = it.get("original_price")
            final = it.get("final_price")
            name  = (it.get("name") or "")[:50]
            keys  = [f"steam:{appid}", f"steam:{appid}:{pct}"]
            in_seen = [k for k in keys if k in seen]
            reason = "ok" if final and final > 0 else "final=0 → отбросится"
            print(f"  appid={appid} pct={pct}% orig={orig} final={final} "
                  f"name={name!r}")
            print(f"    in_seen={in_seen or 'no'} [{reason}]")


def diag_feeds(seen):
    section("Ленты: первые 10 записей с причиной пропуска")
    cutoff = datetime.now(timezone.utc) - timedelta(days=bot.ONLY_FRESH_DAYS)
    for rubric, url, tmo in bot.FEEDS:
        print(f"\n[{rubric}]")
        items = bot.fetch_feed(url, timeout=tmo)
        print(f"  записей всего: {len(items)}")
        for it in items[:10]:
            key = bot.item_key(it)
            pub = it.get("published")
            reasons = []
            if not key:
                reasons.append("no-key")
            if key in seen:
                reasons.append("in-seen")
            if pub is not None:
                if pub.tzinfo is None:
                    pub = pub.replace(tzinfo=timezone.utc)
                if pub < cutoff:
                    reasons.append(f"old({pub.date()})")
            if any(w in (it["title"] + it["summary"]).lower()
                   for w in bot.BLOCK_WORDS):
                reasons.append("block")
            need = bot.RUBRIC_FILTERS.get(rubric)
            if need and not any(w in it["title"].lower() for w in need):
                reasons.append("no-rubric-match")
            if rubric == "Epic Games Store" and bot.is_epic_mystery(it):
                reasons.append("MYSTERY")
            tag = "ПРОЙДЁТ" if not reasons else "skip: " + ",".join(reasons)
            print(f"  - {it['title'][:60]!r}  "
                  f"pub={pub.date() if pub else '?'}  [{tag}]")


def main():
    seen = diag_seen()
    diag_steam(seen)
    diag_feeds(seen)


if __name__ == "__main__":
    main()