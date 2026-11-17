# -*- coding: utf-8 -*-
"""Тесты для бота (v5.13.11). Проверяем самые хрупкие функции."""
import pytest
import vk_giveaways_bot as bot

def test_extract_deadline():
    # Проверяем, что русские даты парсятся
    assert "15 ноября" in bot.extract_deadline("Раздача идет до 15 ноября")
    # Проверяем ISO-даты (2026-11-20)
    assert "20 ноября" in bot.extract_deadline("Deadline: 2026-11-20")
    # Если дат нет — возвращается пустая строка
    assert bot.extract_deadline("Просто текст без дат") == ""

def test_clean_title():
    # Проверяем очистку мобильных заголовков
    assert bot.clean_title("Apple App Store (Game, iOS) - LOK Digital") == "LOK Digital (iOS)"
    assert bot.clean_title("Google Play (Game, Android) - Subway Surfers") == "Subway Surfers (Android)"
    # Обычный заголовок не трогается
    assert bot.clean_title("Cyberpunk 2077") == "Cyberpunk 2077"

def test_fmt_price():
    # Проверяем форматирование цен
    assert bot.fmt_price(129900, "RUB") == "1 299 ₽"
    assert bot.fmt_price(1999, "USD") == "19.99 $"

def test_is_free_weekend():
    # Проверяем детектор бесплатных выходных
    assert bot.is_free_weekend({"title": "Ил-2 Штурмовик: бесплатные выходные", "summary": ""}) is True
    assert bot.is_free_weekend({"title": "Free weekend on Steam", "summary": ""}) is True
    # Обычная раздача не должна определяться как выходные
    assert bot.is_free_weekend({"title": "Раздача игры навсегда", "summary": ""}) is False

def test_migrate_seen():
    # Проверяем миграцию ключей Steam (старый формат -> новый)
    old_seen = {"steam:12345:70", "https://example.com/game"}
    new_seen = bot._migrate_seen(old_seen)
    assert "steam:12345" in new_seen
    assert "steam:12345:70" not in new_seen
    assert "https://example.com/game" in new_seen