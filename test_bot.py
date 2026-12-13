# -*- coding: utf-8 -*-
"""Тесты для бота (v5.14.7). Проверяем самые хрупкие функции и БД."""
import datetime
from unittest.mock import patch
import vk_giveaways_bot as bot

@patch('vk_giveaways_bot.datetime')
def test_extract_deadline(mock_datetime):
    mock_datetime.now.return_value = datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc)
    assert "15 ноября" in bot.extract_deadline("Раздача идет до 15 ноября")
    assert "20 ноября" in bot.extract_deadline("Deadline: 2026-11-20")
    assert bot.extract_deadline("Просто текст без дат") == ""

def test_clean_title():
    assert bot.clean_title("Apple App Store (Game, iOS) - LOK Digital") == "LOK Digital (iOS)"
    assert bot.clean_title("Google Play (Game, Android) - Subway Surfers") == "Subway Surfers (Android)"
    assert bot.clean_title("Cyberpunk 2077") == "Cyberpunk 2077"

def test_fmt_price():
    assert bot.fmt_price(129900, "RUB") == "1 299 ₽"
    assert bot.fmt_price(1999, "USD") == "19.99 $"

def test_is_free_weekend():
    assert bot.is_free_weekend({"title": "Ил-2 Штурмовик: бесплатные выходные", "summary": ""}) is True
    assert bot.is_free_weekend({"title": "Free weekend on Steam", "summary": ""}) is True
    assert bot.is_free_weekend({"title": "Раздача игры навсегда", "summary": ""}) is False

def test_seen_db():
    db = bot.SeenDB(":memory:")
    assert "steam:12345" not in db
    assert len(db) == 0
    db.add("steam:12345")
    assert "steam:12345" in db
    assert len(db) == 1
    db.add("steam:12345")
    assert len(db) == 1

# --- НОВЫЕ ТЕСТЫ ДЛЯ v5.14.7 ---

def test_build_deal_post_with_lowest_price():
    # Проверяем, что бейдж исторического минимума появляется
    deal = {
        "title": "Cyberpunk 2077",
        "link": "https://store.steampowered.com/app/1091500/",
        "discount": {"Россия": "1999 ₽ → 999 ₽ (−50%)"},
        "rating": ("Очень положительные", 85, 1000),
        "is_lowest": True
    }
    post_text = bot.build_deal_post("Скидки Steam", deal)
    assert "ИСТОРИЧЕСКИЙ МИНИМУМ" in post_text
    assert "🔗 <b>Ссылка:</b>" in post_text

def test_build_post_links_list():
    # Проверяем, что если ссылок несколько, они выводятся списком
    item = {
        "title": "Халява",
        "summary": "Раздают 2 игры",
        "link": "https://epicgames.com/free",
        "all_links": [
            "https://epicgames.com/game1",
            "https://epicgames.com/game2"
        ]
    }
    post_text = bot.build_post("Epic Games Store", item)
    assert "1. https://epicgames.com/game1" in post_text
    assert "2. https://epicgames.com/game2" in post_text

def test_rss_generation():
    # Проверяем, что RSS-генератор не падает на пустой базе
    db = bot.SeenDB(":memory:")
    # Просто вызываем функцию, она должна отработать без ошибок
    try:
        bot.generate_rss(db)
        assert True
    except Exception:
        assert False