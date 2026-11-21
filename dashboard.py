# -*- coding: utf-8 -*-
import os
import json
from datetime import datetime
from flask import Flask, render_template_string

app = Flask(__name__)

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>VK Bot Dashboard</title>
    <style>
        body {
            background-color: #121212; color: #e0e0e0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            margin: 0; padding: 20px; display: flex; flex-direction: column; align-items: center;
        }
        h1 { color: #ffffff; margin-bottom: 30px; }
        .container { display: flex; gap: 20px; width: 100%; max-width: 900px; margin-bottom: 30px; }
        .card {
            background-color: #1e1e1e; padding: 20px; border-radius: 10px; box-shadow: 0 4px 6px rgba(0,0,0,0.3);
            flex: 1; border-top: 4px solid #4CAF50;
        }
        .card.warning { border-top-color: #f44336; }
        .card h2 { margin-top: 0; font-size: 14px; text-transform: uppercase; color: #888; letter-spacing: 1px; }
        .card .value { font-size: 24px; font-weight: bold; color: #fff; }
        .card .sub { font-size: 12px; color: #aaa; margin-top: 5px; }
        table { width: 100%; max-width: 900px; border-collapse: collapse; background-color: #1e1e1e; border-radius: 10px; overflow: hidden; box-shadow: 0 4px 6px rgba(0,0,0,0.3); }
        th, td { padding: 12px 15px; text-align: left; border-bottom: 1px solid #333; }
        th { background-color: #2c2c2c; color: #bbb; font-size: 12px; text-transform: uppercase; }
        td { font-size: 14px; }
        a { color: #4CAF50; text-decoration: none; word-break: break-all; }
        a:hover { text-decoration: underline; }
        .btn { background-color: #4CAF50; color: white; padding: 10px 20px; border: none; border-radius: 5px; cursor: pointer; font-size: 14px; margin-top: 20px; }
        .btn:hover { background-color: #45a049; }
    </style>
</head>
<body>
    <h1>🎁 Панель управления VK Bot</h1>

    <div class="container">
        <div class="card {{ 'warning' if health_warning else '' }}">
            <h2>Последний запуск</h2>
            <div class="value">{{ last_run }}</div>
            <div class="sub">Health-check (last_run)</div>
        </div>
        <div class="card {{ 'warning' if post_warning else '' }}">
            <h2>Последний пост</h2>
            <div class="value">{{ last_post }}</div>
            <div class="sub">Источник: {{ last_post_source }}</div>
        </div>
        <div class="card">
            <h2>База seen.json</h2>
            <div class="value">{{ seen_count }}</div>
            <div class="sub">Записей в базе</div>
        </div>
    </div>

    <h2 style="width: 100%; max-width: 900px; text-align: left; color: #fff; margin-bottom: 10px;">Последние 15 записей</h2>
    <table>
        <thead>
            <tr>
                <th>Тип</th>
                <th>Название / Ссылка</th>
            </tr>
        </thead>
        <tbody>
            {% for item in recent_items %}
            <tr>
                <td style="white-space: nowrap;">
                    {% if 'steam:' in item %}🔥 Скидка
                    {% elif 'epic-mystery' in item %}❓ Тизер
                    {% elif '__sched' in item %}⏰ Отложка
                    {% else %}🎁 Раздача{% endif %}
                </td>
                <td><a href="{{ item if 'http' in item else '#' }}" target="_blank">{{ item }}</a></td>
            </tr>
            {% endfor %}
        </tbody>
    </table>

    <button class="btn" onclick="window.location.reload()">Обновить данные</button>
    <p style="color: #666; font-size: 12px; margin-top: 20px;">Не забудь сделать `git pull`, чтобы подтянуть свежие данные с GitHub.</p>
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
    
    last_run_raw = health.get("last_run", "Нет данных")
    last_run = last_run_raw.replace("T", " ")[:16] if last_run_raw != "Нет данных" else last_run_raw
    
    last_post_raw = health.get("last_post", "Нет данных")
    last_post = last_post_raw.replace("T", " ")[:16] if last_post_raw != "Нет данных" else last_post_raw
    last_post_source = health.get("last_post_source", "—")
    last_post_title = health.get("last_post_title", "—")

    # Простая проверка на "зависание" (если данные есть, но они старые)
    health_warning = False
    post_warning = False
    
    try:
        if last_run_raw != "Нет данных":
            dt_run = datetime.fromisoformat(last_run_raw)
            if (datetime.now(dt_run.tzinfo) - dt_run).total_seconds() > 86400: # > 24 часов
                health_warning = True
        if last_post_raw != "Нет данных":
            dt_post = datetime.fromisoformat(last_post_raw)
            if (datetime.now(dt_post.tzinfo) - dt_post).total_seconds() > 259200: # > 3 дней
                post_warning = True
    except Exception:
        pass

    # Берем последние 15 записей (они в конце списка, так как sorted)
    recent_items = []
    if isinstance(seen, list):
        recent_items = list(reversed(seen))[:15]
    elif isinstance(seen, dict):
        recent_items = list(seen.keys())[:15]

    return render_template_string(
        HTML_TEMPLATE,
        last_run=last_run,
        last_post=last_post,
        last_post_source=last_post_source,
        last_post_title=last_post_title,
        seen_count=len(seen),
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