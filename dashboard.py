# -*- coding: utf-8 -*-
"""
dashboard.py — локальная админ-панель VK Giveaways Bot (Flask).
Запуск: C:\Users\FrostByy\.local\bin\python3.15.exe dashboard.py
Открывается в браузере: http://localhost:5000
Панель читает health.json, ratings_cache.json, bot.db и умеет запускать
dry-run, диагностику и git pull. Локальный инструмент, в прод не попадает.
"""
import os
import sys
import json
import subprocess
import sqlite3
from datetime import datetime
from collections import Counter
from flask import Flask, render_template_string, jsonify

app = Flask(__name__)

HTML_TEMPLATE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VK Giveaways Bot — панель</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
<style>
  body { font-family: system-ui, sans-serif; background:#12141a; color:#e8eaf0;
         margin:0; padding:24px; }
  h1 { font-size:1.3rem; margin:0 0 4px; }
  .sub { color:#8a93a6; font-size:.85rem; margin-bottom:20px; }
  .cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr));
           gap:12px; margin-bottom:20px; }
  .card { background:#1c1f29; border-radius:10px; padding:14px 16px; }
  .card .k { color:#8a93a6; font-size:.75rem; text-transform:uppercase; }
  .card .v { font-size:1.05rem; margin-top:4px; }
  .warn { background:#3a2318; border:1px solid #b46a3a; color:#ffc9a3;
          padding:10px 14px; border-radius:8px; margin-bottom:16px; }
  .panel { display:grid; grid-template-columns:1fr 1fr; gap:20px; }
  @media (max-width:900px) { .panel { grid-template-columns:1fr; } }
  .box { background:#1c1f29; border-radius:10px; padding:16px; }
  .box h2 { font-size:1rem; margin:0 0 12px; }
  ul.list { list-style:none; margin:0; padding:0; font-size:.85rem;
            max-height:320px; overflow:auto; }
  ul.list li { padding:4px 0; border-bottom:1px solid #262a36;
               word-break:break-all; }
  table { width:100%; border-collapse:collapse; font-size:.85rem; }
  th,td { text-align:left; padding:4px 6px; border-bottom:1px solid #262a36; }
  button { background:#4a5df0; color:#fff; border:0; border-radius:6px;
           padding:8px 14px; margin-right:8px; margin-bottom:8px; cursor:pointer; }
  button:hover { background:#5b6ef5; }
  pre { background:#0d0f14; border-radius:8px; padding:12px; max-height:340px;
        overflow:auto; font-size:.78rem; white-space:pre-wrap; margin:8px 0 0; }
</style>
</head>
<body>
<h1>🎮 VK Giveaways Bot</h1>
<div class="sub">локальная админ-панель — данные из health.json / bot.db / ratings_cache.json</div>

{% if post_warning %}
<div class="warn">⚠️ Последний пост был более трёх суток назад — проверьте ленты и фильтры (diag.py).</div>
{% endif %}

<div class="cards">
  <div class="card"><div class="k">Последний прогон</div><div class="v">{{ last_run }}</div></div>
  <div class="card"><div class="k">Последний пост</div><div class="v">{{ last_post }}</div></div>
  <div class="card"><div class="k">Источник поста</div><div class="v">{{ last_post_source }}</div></div>
  <div class="card"><div class="k">Записей в seen</div><div class="v">{{ seen_count }}</div></div>
  <div class="card"><div class="k">Кэш рейтингов</div><div class="v">{{ ratings_count }}</div></div>
</div>

<div class="panel">
  <div class="box">
    <h2>Источники постов</h2>
    <canvas id="chart" height="220"></canvas>
  </div>
  <div class="box">
    <h2>Последние записи seen (100)</h2>
    <ul class="list">
      {% for item in recent_items %}<li>{{ item }}</li>{% endfor %}
      {% if not recent_items %}<li>пусто</li>{% endif %}
    </ul>
  </div>
</div>

<div class="panel" style="margin-top:20px;">
  <div class="box">
    <h2>Управление</h2>
    <button onclick="runCmd('dry-run')">Dry-run бота</button>
    <button onclick="runCmd('diag')">Диагностика</button>
    <button onclick="runCmd('git-pull')">git pull</button>
    <pre id="out">Вывод команд появится здесь.</pre>
  </div>
  <div class="box">
    <h2>Кэш рейтингов Steam</h2>
    <table>
      <tr><th>Игра</th><th>Отзывы</th></tr>
      {% for name, r in ratings.items() %}
      <tr><td>{{ name }}</td><td>{{ r.get('desc','?') }} ({{ r.get('pct','?') }}%)</td></tr>
      {% endfor %}
      {% if not ratings %}<tr><td colspan="2">кэш пуст</td></tr>{% endif %}
    </table>
  </div>
</div>

<script>
async function runCmd(action) {
  const out = document.getElementById('out');
  out.textContent = 'Выполняю…';
  try {
    const r = await fetch('/api/run/' + action);
    const j = await r.json();
    out.textContent = j.output;
  } catch (e) { out.textContent = 'Ошибка запроса: ' + e; }
}
const cd = {{ chart_data|safe }};
new Chart(document.getElementById('chart'), {
  type: 'doughnut',
  data: { labels: cd.labels, datasets: [{ data: cd.values }] },
  options: { plugins: { legend: { labels: { color: '#e8eaf0' } } } }
});
</script>
</body>
</html>"""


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
    ratings = load_json_safe("ratings_cache.json")

    seen = []
    if os.path.exists("bot.db"):
        try:
            conn = sqlite3.connect("bot.db")
            cursor = conn.cursor()
            cursor.execute("SELECT key FROM seen ORDER BY rowid DESC LIMIT 100")
            seen = [row[0] for row in cursor.fetchall()]
            conn.close()
        except Exception:
            pass

    # Если bot.db нет — берём последние записи из seen.json (реальная база бота)
    if not seen and os.path.exists("seen.json"):
        try:
            with open("seen.json", encoding="utf-8") as f:
                all_keys = json.load(f)
            seen = list(all_keys)[-100:][::-1]
        except Exception:
            pass

    # Health
    last_run_raw = health.get("last_run", "Нет данных")
    last_run = last_run_raw.replace("T", " ")[:16] if last_run_raw != "Нет данных" else last_run_raw
    last_post_raw = health.get("last_post", "Нет данных")
    last_post = last_post_raw.replace("T", " ")[:16] if last_post_raw != "Нет данных" else last_post_raw
    last_post_source = health.get("last_post_source", "—")

    post_warning = False
    try:
        if last_post_raw != "Нет данных":
            dt_post = datetime.fromisoformat(last_post_raw)
            if (datetime.now(dt_post.tzinfo) - dt_post).total_seconds() > 259200:
                post_warning = True
    except Exception:
        pass

    # Chart Data — categorize seen keys by source
    sources = []
    for item in seen:
        if item.startswith("steam:"):
            sources.append("Steam (скидки)")
        elif "epicgames" in item:
            sources.append("Epic Games")
        elif "vgtimes" in item:
            sources.append("VGTimes")
        elif "itch.io" in item:
            sources.append("itch.io")
        elif "playstation" in item:
            sources.append("PS Plus")
        elif "gog.com" in item:
            sources.append("GOG")
        else:
            sources.append("Другие")

    source_counts = Counter(sources)
    labels = list(source_counts.keys())
    values = list(source_counts.values())
    chart_data = json.dumps({"labels": labels, "values": values})

    return render_template_string(
        HTML_TEMPLATE,
        last_run=last_run, last_post=last_post, last_post_source=last_post_source,
        seen_count=len(seen), ratings_count=len(ratings),
        ratings=ratings, recent_items=seen,
        post_warning=post_warning, chart_data=chart_data
    )


@app.route("/api/run/<action>")
def run_action(action):
    try:
        # sys.executable — тот же питон, что запустил панель: не зависит от PATH
        if action == "dry-run":
            cmd = [sys.executable, "vk_giveaways_bot.py", "--dry-run"]
        elif action == "diag":
            cmd = [sys.executable, "diag.py"]
        elif action == "git-pull":
            cmd = ["git", "pull"]
        else:
            return jsonify({"output": "Неизвестная команда."})

        result = subprocess.run(cmd, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=120)
        output = result.stdout + "\n" + result.stderr
        return jsonify({"output": output if output.strip() else "Команда выполнена без вывода."})
    except Exception as e:
        return jsonify({"output": f"Ошибка при выполнении: {str(e)}"})


if __name__ == "__main__":
    print("=" * 60)
    print("🚀 АДМИН-ПАНЕЛЬ ЗАПУЩЕНА!")
    print("👉 Открой в браузере: http://localhost:5000")
    print("=" * 60)
    app.run(debug=True, port=5000, threaded=True)
