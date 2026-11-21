# -*- coding: utf-8 -*-
import os
import json
import re
from datetime import datetime
from flask import Flask, render_template_string

app = Flask(__name__)

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <!-- Автообновление страницы каждые 60 секунд -->
    <meta http-equiv="refresh" content="60">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>VK Bot Dashboard</title>
    <style>
        body {
            background-color: #121212; color: #e0e0e0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            margin: 0; padding: 20px; display: flex; flex-direction: column; align-items: center;
        }
        h1 { color: #ffffff; margin-bottom: 30px; }
        h2 { width: 100%; max-width: 1000px; text-align: left; color: #fff; margin: 30px 0 15px 0; border-bottom: 1px solid #333; padding-bottom: 10px; }
        .container { display: flex; gap: 20px; width: 100%; max-width: 1000px; margin-bottom: 20px; flex-wrap: wrap; }
        .card {
            background-color: #1e1e1e; padding: 20px; border-radius: 10px; box-shadow: 0 4px 6px rgba(0,0,0,0.3);
            flex: 1; min-width: 200px; border-top: 4px solid #4CAF50;
        }
        .card.warning { border-top-color: #f44336; }
        .card h3 { margin-top: 0; font-size: 13px; text-transform: uppercase; color: #888; letter-spacing: 1px; }
        .card .value { font-size: 22px; font-weight: bold; color: #fff; }
        .card .sub { font-size: 12px; color: #aaa; margin-top: 5px; }
        table { width: 100%; max-width: 1000px; border-collapse: collapse; background-color: #1e1e1e; border-radius: 10px; overflow: hidden; box-shadow: 0 4px 6px rgba(0,0,0,0.3); }
        th, td { padding: 12px 15px; text-align: left; border-bottom: 1px solid #333; }
        th { background-color: #2c2c2c; color: #bbb; font-size: 12px; text-transform: uppercase; }
        td { font-size: 14px; }
        a { color: #4CAF50; text-decoration: none; }
        a:hover { text-decoration: underline; }
        .badge { padding: 3px 8px; border-radius: 4px; font-size: 12px; font-weight: bold; background: #333; }
        .badge.steam { background: #171a21; color: #66c0f4; border: 1px solid #66c0f4; }
        .badge.epic { background: #2a2a2a; color: #fff; border: 1px solid #fff; }
        .badge.other { background: #333; color: #ddd; }
        .btn { background-color: #4CAF50; color: white; padding: 10px 20px; border: none; border-radius: 5px; cursor: pointer; font-size: 14px; margin-top: 20px; }
        .btn:hover { background-color: #45a049; }
    </style>
</head>
<body>
    <h1>🎁 Панель управления VK Bot</h1>

    <div class="container">
        <div class="card {{ 'warning' if health_warning else '' }}">
            <h3>Последний запуск</h3>
            <div class="value">{{ last_run }}</div>
            <div class="sub">Статус: {{ "Тревога!" if health_warning else "ОК" }}</div>
        </div>
        <div class="card {{ 'warning' if post_warning else '' }}">
            <h3>Последний пост</h3>
            <div class="value">{{ last_post }}</div>
            <div class="sub">{{ last_post_source }} | {{ last_post_title }}</div>
        </div>
        <div class="card">
            <h3>База данных</h3>
            <div class="value">{{ seen_count }}</div>
            <div class="sub">Записей в seen.json</div>
        </div>
        <div class="card">
            <h3>Кэш рейтингов</h3>
            <div class="value">{{ ratings_count }}</div>
            <div class="sub">Игр в кэше Steam</div>
        </div>
    </div>

    <h2>🔥 Кэш рейтингов Steam (TTL 7 дней)</h2>
    <table>
        <thead>
            <tr>
                <th>AppID</th>
                <th>Рейтинг</th>
                <th>Всего отзывов</th>
                <th>Обновлено</th>
            </tr>
        </thead>
        <tbody>
            {% for appid, data in ratings.items() %}
            <tr>
                <td><a href="https://store.steampowered.com/app/{{ appid }}/" target="_blank">Steam App {{ appid }}</a></td>
                <td>{{ data.desc }} ({{ data.pct }}%)</td>
                <td>{{ data.total }}</td>
                <td style="color: #888;">{{ data.updated.replace('T', ' ')[:16] }}</td>
            </tr>
            {% else %}
            <tr><td colspan="4" style="text-align: center; color: #888;">Кэш пуст</td></tr>
            {% endfor %}
        </tbody>
    </table>

    <h2>📝 Последние 15 записей (seen.json)</h2>
    <table>
        <thead>
            <tr>
                <th>Тип</th>
                <th>Ссылка / Данные</th>
            </tr>
        </thead>
        <tbody>
            {% for item in recent_items %}
            <tr>
                <td style="white-space: nowrap;">
                    {% if item.startswith('steam:') %}
                        <span class="badge steam">Steam</span>
                    {% elif item.startswith('epic-mystery') %}
                        <span class="badge epic">Epic Mystery</span>
                    {% elif item.startswith('__sched') %}
                        <span class="badge">Отложка</span>
                    {% else %}
                        <span class="badge other">Раздача</span>
                    {% endif %}
                </td>
                <td>
                    {% if item.startswith('steam:') %}
                        {% set appid = item.split(':')[1] %}
                        <a href="https://store.steampowered.com/app/{{ appid }}/" target="_blank">Скидка на игру (AppID {{ appid }})</a>
                    {% elif item.startswith('__sched') %}
                        {{ item }}
                    {% else %}
                        <a href="{{ item if 'http' in item else '#' }}" target="_blank">{{ item[:80] }}{% if item|length > 80 %}...{% endif %}</a>
                    {% endif %}
                </td>
            </tr>
            {% endfor %}
        </tbody>
    </table>

    <button class="btn" onclick="window.location.reload()">Обновить данные</button>
    <p style="color: #666; font-size: 12px; margin-top: 20px;">Автообновление каждые 60 сек. Для синхронизации с сервером сделай <code>git pull</code>.</p>
</body>
</html>
"""

def load_json_safe(filename):
    if not os.path.exists(filename):
        return {}
    try:
        with open(filename, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

@app.route("/")
def index():
    health = load_json_safe("health.json")
    seen = load_json_safe("seen.json")
    ratings = load_json_safe("ratings_cache.json")
    
    # Обработка health.json
    last_run_raw = health.get("last_run", "Нет данных")
    last_run = last_run_raw.replace("T", " ")[:16] if last_run_raw != "Нет данных" else last_run_raw
    
    last_post_raw = health.get("last_post", "Нет данных")
    last_post = last_post_raw.replace("T", " ")[:16] if last_post_raw != "Нет данных" else last_post_raw
    last_post_source = health.get("last_post_source", "—")
    last_post_title = health.get("last_post_title", "—")

    # Проверка на зависание
    health_warning = False
    post_warning = False
    try:
        if last_run_raw != "Нет данных":
            dt_run = datetime.fromisoformat(last_run_raw)
            if (datetime.now(dt_run.tzinfo) - dt_run).total_seconds() > 86400:
                health_warning = True
        if last_post_raw != "Нет данных":
            dt_post = datetime.fromisoformat(last_post_raw)
            if (datetime.now(dt_post.tzinfo) - dt_post).total_seconds() > 259200:
                post_warning = True
    except Exception:
        pass

    # Берем последние 15 записей
    recent_items = []
    if isinstance(seen, list):
        recent_items = list(reversed(seen))[:15]

    return render_template_string(
        HTML_TEMPLATE,
        last_run=last_run,
        last_post=last_post,
        last_post_source=last_post_source,
        last_post_title=last_post_title,
        seen_count=len(seen),
        ratings_count=len(ratings),
        ratings=ratings,
        recent_items=recent_items,
        health_warning=health_warning,
        post_warning=post_warning
    )

if __name__ == "__main__":
    print("=" * 50)
    print("🚀 Дашборд запущен! Открой в браузере:")
    print("👉 http://localhost:5000")
    print("=" * 50)
    app.run(debug=True, port=5000)