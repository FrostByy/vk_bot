# -*- coding: utf-8 -*-
"""Тесты для бота (v5.13.17). Проверяем самые хрупкие функции и БД."""
import datetime
from unittest.mock import patch
import vk_giveaways_bot as bot

@patch('vk_giveaways_bot.datetime')
def test_extract_deadline(mock_datetime):
    # "Замораживаем" время на 1 ноября 2026 года, чтобы 15 ноября было в будущем
    mock_datetime.now.return_value = datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc)
    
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

def test_seen_db():
    # Проверяем работу SQLite базы данных (в оперативной памяти)
    db = bot.SeenDB(":memory:")
    
    # Изначально база пуста
    assert "steam:12345" not in db
    assert len(db) == 0
    
    # Добавляем запись и проверяем
    db.add("steam:12345")
    assert "steam:12345" in db
    assert "steam:999" not in db
    assert len(db) == 1
    
    # Повторное добавление не должно создавать дубль
    db.add("steam:12345")
    assert len(db) == 1