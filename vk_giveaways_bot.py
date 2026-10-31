#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VK Giveaways Bot v2 — публикует бесплатные игры (раздачи) в сообщество ВК.
Источники: RSS/Atom-лента LootScraper (Epic, GOG, Steam, Amazon Prime, Humble,
Epic Mobile, App Store, Google Play) + русскоязычная лента VGTimes.

Запуск: python vk_giveaways_bot.py [--dry-run]
На GitHub Actions запускается по расписанию (см. vk_giveaways.yml).

Переменные окружения:
  VK_TOKEN     — ключ доступа сообщества (права: Управление сообществом + Фотографии)
  VK_GROUP_ID  — числовой ID сообщества (например, 123456789)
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

FEEDS = [
    ("LootScraper", "https://feed.eikowagenknecht.com/lootscraper.xml"),
    ("Халява (RU)", "https://vgtimes.ru/rss.xml"),
]
# Если какая-то лента отдаёт 404 — возьмите точную ссылку со страницы
# https://feed.eikowagenknecht.com/ и замените её в списке выше.

MAX_POSTS_PER_RUN = 5       # максимум постов за один запуск
POST_DELAY_SECONDS = 0      # пауза между постами (например, 300 = 5 минут)
ONLY_FRESH_DAYS = 14        # игнорировать записи старше N дней (в т.ч. при первом запуске)
SEEN_FILE = "seen.json"     # база уже опубликованных записей

# Слова в заголовке/описании, при которых пост пропускается (lowercase)
BLOCK_WORDS = []            # пример: ["beta", "playtest"]

# Для общих новостных лент: пост публикуется, только если в заголовке
# есть одно из этих слов (иначе пойдут и обычные новости, а не раздачи).
RUBRIC_FILTERS = {
    "Халява (RU)": ["халява", "бесплатн", "раздач"],
}