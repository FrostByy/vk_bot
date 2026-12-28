# -*- coding: utf-8 -*-
"""Тесты для бота v5.18.0. Покрывают хрупкие функции, БД и дедупликацию."""
import datetime
from datetime import timedelta, timezone
from unittest.mock import patch
import vk_giveaways_bot as bot


# ---------- extract_deadline ----------

@patch('vk_giveaways_bot.datetime')
def test_extract_deadline(mock_datetime):
    mock_datetime.now.return_value = datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc)
    assert "15 ноября" in bot.extract_deadline("Раздача идет до 15 ноября")
    assert "20 ноября" in bot.extract_deadline("Deadline: 2026-11-20")
    assert bot.extract_deadline("Просто текст без дат") == ""


def test_extract_deadline_english_future():
    tz = bot.ZoneInfo(bot.SCHEDULE_TZ)
    future = datetime.datetime.now(tz) + timedelta(days=5)
    dl = bot.extract_deadline(f"Free until {future.strftime('%B %d')}")
    assert "Успей до" in dl


# ---------- clean_title / fmt_price ----------

def test_clean_title():
    assert bot.clean_title("Apple App Store (Game, iOS) - LOK Digital") == "LOK Digital (iOS)"
    assert bot.clean_title("Google Play (Game, Android) - Subway Surfers") == "Subway Surfers (Android)"
    assert bot.clean_title("Cyberpunk 2077") == "Cyberpunk 2077"
    assert bot.clean_title("Epic Games (Game, PC) - Sea of Stars: Sunset Edition") == "Sea of Stars: Sunset Edition"


def test_fmt_price():
    assert bot.fmt_price(129900, "RUB") == "1 299 ₽"
    assert bot.fmt_price(1999, "USD") == "19.99 $"


# ---------- is_free_weekend ----------

def test_is_free_weekend():
    assert bot.is_free_weekend({"title": "Ил-2 Штурмовик: бесплатные выходные", "summary": ""}) is True
    assert bot.is_free_weekend({"title": "Free weekend on Steam", "summary": ""}) is True
    assert bot.is_free_weekend({"title": "Раздача игры навсегда", "summary": ""}) is False


# ---------- SeenDB ----------

def test_seen_db():
    db = bot.SeenDB(":memory:")
    assert "steam:12345" not in db
    assert len(db) == 0
    db.add("steam:12345")
    assert "steam:12345" in db
    assert len(db) == 1
    db.add("steam:12345")
    assert len(db) == 1


def test_seen_ttl_cleanup(tmp_path):
    db_path = str(tmp_path / "bot.db")
    db = bot.SeenDB(db_path)
    old = (datetime.datetime.now(timezone.utc) - timedelta(days=bot.SEEN_TTL_DAYS + 5)).isoformat()
    db.conn.execute(
        "INSERT INTO seen (key, added_at) VALUES (?, ?)",
        ("giveaway_title:deathloop", old),
    )
    db.conn.commit()
    db._cleanup()
    assert "giveaway_title:deathloop" not in db


# ---------- build_deal_post ----------

def test_build_deal_post_with_lowest_price():
    deal = {
        "title": "Cyberpunk 2077",
        "link": "https://store.steampowered.com/app/1091500/",
        "discount": {"Россия": "1999 ₽ → 999 ₽ (−50%)"},
        "rating": ("Очень положительные", 85, 1000),
        "is_lowest": True,
    }
    post_text = bot.build_deal_post("Скидки Steam", deal)
    assert "ИСТОРИЧЕСКИЙ МИНИМУМ" in post_text
    assert "🔗 <b>Ссылка:</b>" in post_text


# ---------- build_post / all_links ----------

def test_build_post_links_list():
    item = {
        "title": "Халява",
        "summary": "Раздают 2 игры",
        "link": "https://epicgames.com/free",
        "all_links": [
            "https://epicgames.com/game1",
            "https://epicgames.com/game2",
        ],
    }
    post_text = bot.build_post("Epic Games Store", item)
    assert "1. https://epicgames.com/game1" in post_text
    assert "2. https://epicgames.com/game2" in post_text


# ---------- hashtags / weekend CTA ----------

def test_build_giveaway_post_weekend_cta_and_hashtag():
    item = {
        "title": "Test Game",
        "summary": "Free weekend on Steam!",
        "link": "https://store.steampowered.com/app/1/",
    }
    text = bot.build_post("Steam", item)
    assert bot.CTA_WEEKEND_TEXT in text
    assert "#Steam" in text


# ---------- RSS ----------

def test_rss_generation():
    db = bot.SeenDB(":memory:")
    try:
        bot.generate_rss(db)
        assert True
    except Exception:
        assert False


# ---------- дедупликация ----------

def test_giveaway_title_key_cross_source():
    assert bot.giveaway_title_key("DEATHLOOP (Epic Games) Giveaway") == \
           bot.giveaway_title_key("DEATHLOOP")
    assert bot.giveaway_title_key("Sea of Stars: Sunset Edition (Game, PC)") == \
           bot.giveaway_title_key("Sea of Stars: Sunset Edition")


def test_backfill_giveaway_titles_memory():
    db = bot.SeenDB(":memory:")
    db.add("gamerpower:deathloop (epic games) giveaway")
    bot.backfill_giveaway_titles(db)
    assert "giveaway_title:deathloop" in db


# ---------- v5.18.0: TG escape ----------

def test_tg_escape_preserves_bold():
    assert bot._tg_escape("<b>A & B</b>") == "<b>A &amp; B</b>"
    assert bot._tg_escape("x < y & z > w") == "x &lt; y &amp; z &gt; w"
    assert bot._tg_escape("no tags") == "no tags"
    assert bot._tg_escape("") == ""


# ---------- v5.18.0: parse price ----------

def test_parse_price_to_cents():
    assert bot._parse_price_to_cents("1 299 ₽") == 129900
    assert bot._parse_price_to_cents("19.99 $") == 1999
    assert bot._parse_price_to_cents("19,99 €") == 1999
    assert bot._parse_price_to_cents("Бесплатно") == 0
    assert bot._parse_price_to_cents("Free") == 0
    assert bot._parse_price_to_cents("") is None