# -*- coding: utf-8 -*-
import os
import json
import subprocess
from datetime import datetime
from collections import Counter
from urllib.parse import urlparse
from flask import Flask, render_template_string, jsonify, request

app = Flask(__name__)

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>VK Bot Admin Panel</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
        body { font-family: 'Inter', sans-serif; background-color: #0f172a; color: #f8fafc; }
        .glass { background: rgba(30, 41, 59, 0.7); backdrop-filter: blur(10px); border: 1px solid rgba(255,255,255,0.1); }
        .terminal { background-color: #000000; color: #10b981; font-family: 'Courier New', Courier, monospace; padding: 1rem; border-radius: 0.5rem; height: 400px; overflow-y: auto; font-size: 0.875rem; white-space: pre-wrap; }
        /* Скроллбар */
        ::-webkit-scrollbar { width: 8px; height: 8px; }
        ::-webkit-scrollbar-track { background: #0f172a; }
        ::-webkit-scrollbar-thumb { background: #334155; border-radius: 4px; }
        ::-webkit-scrollbar-thumb:hover { background: #475569; }
    </style>
</head>
<body class="min-h-screen flex">

    <!-- Sidebar -->
    <aside class="w-64 glass border-r border-slate-700 hidden md:flex flex-col">
        <div class="p-6 border-b border-slate-700">
            <h1 class="text-xl font-bold text-white flex items-center gap-2">
                <span class="text-2xl">🎁</span> VK Bot Panel
            </h1>
        </div>
        <nav class="flex-1 p-4 space-y-2">
            <a href="#" class="flex items-center gap-3 px-4 py-3 bg-blue-600/20 text-blue-400 rounded-lg border border-blue-500/30">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6"></path></svg>
                Дашборд
            </a>
        </nav>
        <div class="p-4 border-t border-slate-700 text-xs text-slate-400 text-center">
            Работает локально<br>v5.13.15
        </div>
    </aside>

    <!-- Main Content -->
    <main class="flex-1 p-6 md:p-10 overflow-y-auto h-screen">
        
        <!-- Top Cards -->
        <div class="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
            <div class="glass p-5 rounded-xl border-l-4 border-green-500">
                <p class="text-sm text-slate-400 font-medium mb-1">Последний запуск</p>
                <h3 class="text-2xl font-bold">{{ last_run }}</h3>
                <p class="text-xs text-green-400 mt-2">✓ Health-check</p>
            </div>
            <div class="glass p-5 rounded-xl border-l-4 {{ 'border-red-500' if post_warning else 'border-blue-500' }}">
                <p class="text-sm text-slate-400 font-medium mb-1">Последний пост</p>
                <h3 class="text-2xl font-bold">{{ last_post }}</h3>
                <p class="text-xs {{ 'text-red-400' if post_warning else 'text-blue-400' }} mt-2">{{ last_post_source }}</p>
            </div>
            <div class="glass p-5 rounded-xl border-l-4 border-purple-500">
                <p class="text-sm text-slate-400 font-medium mb-1">База данных</p>
                <h3 class="text-2xl font-bold">{{ seen_count }}</h3>
                <p class="text-xs text-purple-400 mt-2">Записей в seen.json</p>
            </div>
            <div class="glass p-5 rounded-xl border-l-4 border-orange-500">
                <p class="text-sm text-slate-400 font-medium mb-1">Кэш Steam</p>
                <h3 class="text-2xl font-bold">{{ ratings_count }}</h3>
                <p class="text-xs text-orange-400 mt-2">Игр в кэше рейтингов</p>
            </div>
        </div>

        <!-- Actions & Chart -->
        <div class="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-8">
            <!-- Actions -->
            <div class="glass p-6 rounded-xl lg:col-span-1">
                <h2 class="text-lg font-semibold mb-4 text-white">🛠 Управление</h2>
                <div class="space-y-3">
                    <button onclick="runCommand('dry-run')" class="w-full flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-500 text-white font-medium py-2 px-4 rounded-lg transition">
                        🧪 Запустить Dry-run
                    </button>
                    <button onclick="runCommand('diag')" class="w-full flex items-center justify-center gap-2 bg-slate-700 hover:bg-slate-600 text-white font-medium py-2 px-4 rounded-lg transition">
                        🔍 Запустить diag.py
                    </button>
                    <button onclick="runCommand('git-pull')" class="w-full flex items-center justify-center gap-2 bg-slate-700 hover:bg-slate-600 text-white font-medium py-2 px-4 rounded-lg transition">
                        ⬇️ Синхронизировать (git pull)
                    </button>
                </div>
                <div class="mt-4 text-xs text-slate-400">
                    * Команды выполняются на вашем ПК. Результат появится в терминале ниже.
                </div>
            </div>

            <!-- Chart -->
            <div class="glass p-6 rounded-xl lg:col-span-2 relative h-64">
                <h2 class="text-lg font-semibold mb-2 text-white">📊 Источники раздач</h2>
                <div class="h-full w-full flex justify-center items-center">
                    <canvas id="sourceChart"></canvas>
                </div>
            </div>
        </div>

        <!-- Terminal -->
        <div class="glass p-6 rounded-xl mb-8">
            <h2 class="text-lg font-semibold mb-4 text-white flex justify-between">
                <span>💻 Терминал (вывод команд)</span>
                <button onclick="document.getElementById('terminal').innerHTML='Ожидание команды...'" class="text-sm text-slate-400 hover:text-white">Очистить</button>
            </h2>
            <div id="terminal" class="terminal">Ожидание команды...</div>
        </div>

        <!-- Tables -->
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <!-- Seen List -->
            <div class="glass rounded-xl overflow-hidden">
                <div class="p-4 border-b border-slate-700 flex justify-between items-center">
                    <h2 class="text-lg font-semibold text-white">📝 Последние записи</h2>
                    <input type="text" id="searchSeen" onkeyup="filterTable('seenTable', 1, 'searchSeen')" placeholder="Поиск..." class="bg-slate-800 text-sm text-white px-3 py-1 rounded border border-slate-600 focus:outline-none focus:border-blue-500">
                </div>
                <div class="max-h-96 overflow-y-auto">
                    <table class="w-full text-left" id="seenTable">
                        <thead class="bg-slate-800 text-xs text-slate-400 uppercase sticky top-0">
                            <tr>
                                <th class="px-4 py-3">Тип</th>
                                <th class="px-4 py-3">Ссылка / Название</th>
                            </tr>
                        </thead>
                        <tbody class="text-sm divide-y divide-slate-700/50">
                            {% for item in recent_items %}
                            <tr class="hover:bg-slate-800/50 transition">
                                <td class="px-4 py-3 whitespace-nowrap">
                                    {% if item.startswith('steam:') %}<span class="bg-blue-900/50 text-blue-300 px-2 py-1 rounded text-xs border border-blue-700/50">Steam</span>
                                    {% elif item.startswith('epic-mystery') %}<span class="bg-slate-700 text-white px-2 py-1 rounded text-xs border border-slate-500">Epic Mystery</span>
                                    {% elif item.startswith('__sched') %}<span class="bg-yellow-900/50 text-yellow-300 px-2 py-1 rounded text-xs border border-yellow-700/50">Отложка</span>
                                    {% else %}<span class="bg-green-900/50 text-green-300 px-2 py-1 rounded text-xs border border-green-700/50">Раздача</span>{% endif %}
                                </td>
                                <td class="px-4 py-3 text-slate-300 truncate max-w-xs">
                                    {% if item.startswith('steam:') %}
                                        <a href="https://store.steampowered.com/app/{{ item.split(':')[1] }}/" target="_blank" class="hover:text-blue-400 underline decoration-slate-500">Игра AppID {{ item.split(':')[1] }}</a>
                                    {% elif item.startswith('http') %}
                                        <a href="{{ item }}" target="_blank" class="hover:text-blue-400 underline decoration-slate-500">{{ item }}</a>
                                    {% else %}
                                        {{ item }}
                                    {% endif %}
                                </td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
            </div>

            <!-- Ratings Cache -->
            <div class="glass rounded-xl overflow-hidden">
                <div class="p-4 border-b border-slate-700 flex justify-between items-center">
                    <h2 class="text-lg font-semibold text-white">🔥 Кэш рейтингов</h2>
                    <input type="text" id="searchRatings" onkeyup="filterTable('ratingsTable', 0, 'searchRatings')" placeholder="Поиск по AppID..." class="bg-slate-800 text-sm text-white px-3 py-1 rounded border border-slate-600 focus:outline-none focus:border-blue-500">
                </div>
                <div class="max-h-96 overflow-y-auto">
                    <table class="w-full text-left" id="ratingsTable">
                        <thead class="bg-slate-800 text-xs text-slate-400 uppercase sticky top-0">
                            <tr>
                                <th class="px-4 py-3">AppID</th>
                                <th class="px-4 py-3">Рейтинг</th>
                                <th class="px-4 py-3">Обновлено</th>
                            </tr>
                        </thead>
                        <tbody class="text-sm divide-y divide-slate-700/50">
                            {% for appid, data in ratings.items() %}
                            <tr class="hover:bg-slate-800/50 transition">
                                <td class="px-4 py-3 text-slate-300"><a href="https://store.steampowered.com/app/{{ appid }}/" target="_blank" class="hover:text-blue-400 underline decoration-slate-500">{{ appid }}</a></td>
                                <td class="px-4 py-3">
                                    <span class="{{ 'text-green-400' if data.pct >= 80 else 'text-yellow-400' if data.pct >= 70 else 'text-red-400' }}">
                                        {{ data.desc }} ({{ data.pct }}%)
                                    </span>
                                </td>
                                <td class="px-4 py-3 text-slate-400 text-xs">{{ data.updated.replace('T', ' ')[:16] }}</td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>

    </main>

    <script>
        // Запуск команд через API
        async function runCommand(action) {
            const term = document.getElementById('terminal');
            term.innerHTML = `> Запуск ${action}... Пожалуйста, подождите.`;
            term.scrollTop = term.scrollHeight;
            
            try {
                const response = await fetch(`/api/run/${action}`);
                const data = await response.json();
                term.innerHTML = `> Результат выполнения: ${action}\n\n` + data.output;
                term.scrollTop = term.scrollHeight;
            } catch (e) {
                term.innerHTML += `\n\n[Ошибка сети] ${e.message}`;
            }
        }

        // Поиск по таблицам
        function filterTable(tableId, colIndex, inputId) {
            const filter = document.getElementById(inputId).value.toLowerCase();
            const table = document.getElementById(tableId);
            const rows = table.getElementsByTagName("tr");
            
            for (let i = 1; i < rows.length; i++) {
                const td = rows[i].getElementsByTagName("td")[colIndex];
                if (td) {
                    const txtValue = td.textContent || td.innerText;
                    rows[i].style.display = txtValue.toLowerCase().includes(filter) ? "" : "none";
                }
            }
        }

        // График
        const ctx = document.getElementById('sourceChart').getContext('2d');
        const chartData = {{ chart_data | safe }};
        
        new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: chartData.labels,
                datasets: [{
                    data: chartData.values,
                    backgroundColor: ['#3b82f6', '#10b981', '#8b5cf6', '#f59e0b', '#ef4444', '#64748b'],
                    borderWidth: 0,
                    hoverOffset: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: 'right', labels: { color: '#cbd5e1' } }
                },
                cutout: '70%'
            }
        });
    </script>
</body>
</html>
"""

def load_json_safe(filename):
    if not os.path.exists(filename): return {}
    try:
        with open(filename, encoding="utf-8") as f: return json.load(f)
    except Exception: return {}

def get_domain_name(url):
    if not isinstance(url, str): return "Другое"
    try:
        domain = urlparse(url).netloc.replace("www.", "")
        if "epicgames" in domain: return "Epic Games"
        if "vgtimes" in domain: return "VGTimes"
        if "playstation" in domain: return "PS Plus"
        if "itch.io" in domain: return "itch.io"
        if "gog.com" in domain: return "GOG"
        if "steampowered" in domain: return "Steam"
        return domain
    except:
        return "Другое"

@app.route("/")
def index():
    health = load_json_safe("health.json")
    seen = load_json_safe("seen.json")
    ratings = load_json_safe("ratings_cache.json")
    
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
            if (datetime.now(dt_post.tzinfo) - dt_post).total_seconds() > 259200: post_warning = True
    except: pass

    # Chart Data
    sources = []
    if isinstance(seen, list):
        for item in seen:
            if item.startswith("steam:"): sources.append("Steam (скидки)")
            elif "epicgames" in item: sources.append("Epic Games")
            elif "vgtimes" in item: sources.append("VGTimes")
            elif "itch.io" in item: sources.append("itch.io")
            elif "playstation" in item: sources.append("PS Plus")
            elif "gog.com" in item: sources.append("GOG")
            else: sources.append("Другие")
            
        source_counts = Counter(sources)
        labels = list(source_counts.keys())
        values = list(source_counts.values())
    else:
        labels, values = [], []

    chart_data = json.dumps({"labels": labels, "values": values})

    recent_items = []
    if isinstance(seen, list):
        recent_items = list(reversed(seen))[:100] # Увеличили до 100 для поиска

    return render_template_string(
        HTML_TEMPLATE,
        last_run=last_run, last_post=last_post, last_post_source=last_post_source,
        seen_count=len(seen), ratings_count=len(ratings),
        ratings=ratings, recent_items=recent_items,
        post_warning=post_warning, chart_data=chart_data
    )

@app.route("/api/run/<action>")
def run_action(action):
    try:
        if action == "dry-run":
            cmd = ["python", "vk_giveaways_bot.py", "--dry-run"]
        elif action == "diag":
            cmd = ["python", "diag.py"]
        elif action == "git-pull":
            cmd = ["git", "pull"]
        else:
            return jsonify({"output": "Неизвестная команда."})
        
        # Запускаем процесс и перехватываем вывод
        result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        output = result.stdout + "\n" + result.stderr
        return jsonify({"output": output if output.strip() else "Команда выполнена без вывода."})
    except Exception as e:
        return jsonify({"output": f"Ошибка при выполнении: {str(e)}"})

if __name__ == "__main__":
    print("=" * 60)
    print("🚀 АДМИН-ПАНЕЛЬ ЗАПУЩЕНА!")
    print("👉 Открой в браузере: http://localhost:5000")
    print("=" * 60)
    # threaded=True важно, чтобы длинные команды (типа dry-run) 
    # не блокировали загрузку самого сайта
    app.run(debug=True, port=5000, threaded=True)