# -*- coding: utf-8 -*-
"""Локальная админ-панель v5.18.1.

Новое по сравнению с v5.13.18:
- Health-баннер (авто-опрос /api/health, цвет по статусу)
- Кнопки workflow_dispatch: «Run bot» и «Health check» через GitHub API
- Просмотр bot.log с фильтрами (all / err / warn / skip)
- Dry-run preview: парсит [RUBRIC]/[IMAGE]/[POLL] и рисует карточки
- Удаление ключей из seen (кнопка ✕)
- Секция «Обложки»: список + orphan-флаг + кнопка «Почистить»
- /api/price-history/<appid> (данные; спарклайн недоступен — хранится только минимум)
"""
import os
import sys
import json
import subprocess
import sqlite3
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta
from collections import Counter
from flask import Flask, render_template_string, jsonify, request

app = Flask(__name__)

GITHUB_REPO = os.environ.get("GITHUB_REPO", "FrostByy/vk_bot")
GH_PAT = os.environ.get("GH_PAT", "")
WORKFLOW_MAP = {
    "bot": "vk_giveaways.yaml",   # было vk_giveaways.yml
    "ci": "ci.yaml",
    "health": "healthcheck.yaml",
}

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
        ::-webkit-scrollbar { width: 8px; height: 8px; }
        ::-webkit-scrollbar-track { background: #0f172a; }
        ::-webkit-scrollbar-thumb { background: #334155; border-radius: 4px; }
        ::-webkit-scrollbar-thumb:hover { background: #475569; }
        .log-line { padding: 2px 4px; border-radius: 2px; }
        .log-err { color: #fca5a5; background: rgba(239,68,68,0.1); }
        .log-warn { color: #fcd34d; }
        .log-skip { color: #93c5fd; }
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
            <a href="#top" class="flex items-center gap-3 px-4 py-3 bg-blue-600/20 text-blue-400 rounded-lg border border-blue-500/30">
                Дашборд
            </a>
            <a href="#logs" class="flex items-center gap-3 px-4 py-2 text-slate-300 hover:text-white rounded-lg">
                📜 Логи
            </a>
            <a href="#covers" class="flex items-center gap-3 px-4 py-2 text-slate-300 hover:text-white rounded-lg">
                🖼 Обложки
            </a>
        </nav>
        <div class="p-4 border-t border-slate-700 text-xs text-slate-400 text-center">
            Работает локально<br>v5.18.1 (SQLite)
        </div>
    </aside>

    <!-- Main Content -->
    <main class="flex-1 p-6 md:p-10 overflow-y-auto h-screen" id="top">

        <!-- Health banner (auto-fetched) -->
        <div id="healthBanner" class="glass rounded-xl p-4 mb-6 border-l-4 border-slate-500">
            <div class="flex items-center justify-between flex-wrap gap-2">
                <div>
                    <span class="text-sm text-slate-400">Статус:</span>
                    <span id="healthStatus" class="text-lg font-semibold text-slate-300">загрузка…</span>
                </div>
                <div id="healthDetails" class="text-sm text-slate-300 flex flex-wrap gap-3"></div>
            </div>
            <div id="healthProblems" class="text-sm text-red-300 mt-2 hidden"></div>
        </div>

        <!-- Top Cards -->
        <div class="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
            <div class="glass p-5 rounded-xl border-l-4 {{ 'border-red-500' if run_warning else 'border-green-500' }}">
                <p class="text-sm text-slate-400 font-medium mb-1">Последний запуск</p>
                <h3 class="text-2xl font-bold">{{ last_run }}</h3>
                <p class="text-xs {{ 'text-red-400' if run_warning else 'text-green-400' }} mt-2">{{ last_run_age }}</p>
            </div>
            <div class="glass p-5 rounded-xl border-l-4 {{ 'border-red-500' if post_warning else 'border-blue-500' }}">
                <p class="text-sm text-slate-400 font-medium mb-1">Последний пост</p>
                <h3 class="text-2xl font-bold">{{ last_post }}</h3>
                <p class="text-xs {{ 'text-red-400' if post_warning else 'text-blue-400' }} mt-2">{{ last_post_source }}</p>
            </div>
            <div class="glass p-5 rounded-xl border-l-4 border-purple-500">
                <p class="text-sm text-slate-400 font-medium mb-1">База данных</p>
                <h3 class="text-2xl font-bold">{{ seen_count }}</h3>
                <p class="text-xs text-purple-400 mt-2">Записей в bot.db</p>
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
                    <hr class="border-slate-700 my-2">
                    <button onclick="dispatchWorkflow('bot')" class="w-full flex items-center justify-center gap-2 bg-emerald-600 hover:bg-emerald-500 text-white font-medium py-2 px-4 rounded-lg transition">
                        🚀 Run bot (GitHub Actions)
                    </button>
                    <button onclick="dispatchWorkflow('health')" class="w-full flex items-center justify-center gap-2 bg-indigo-600 hover:bg-indigo-500 text-white font-medium py-2 px-4 rounded-lg transition">
                        🏥 Health check (GitHub Actions)
                    </button>
                </div>
                <div class="mt-4 text-xs text-slate-400">
                    * Локальные команды выполняются на вашем ПК.
                    Dispatch — на серверах GitHub (нужен GH_PAT в env).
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

        <!-- Dry-run preview (shown after dry-run) -->
        <div id="dryrunPreview" class="hidden mb-8">
            <h2 class="text-lg font-semibold mb-3 text-white">🖼 Предпросмотр dry-run</h2>
            <div id="dryrunCards" class="grid grid-cols-1 md:grid-cols-2 gap-4"></div>
        </div>

        <!-- Logs -->
        <div class="glass p-6 rounded-xl mb-8" id="logs">
            <div class="flex justify-between items-center mb-4 flex-wrap gap-2">
                <h2 class="text-lg font-semibold text-white">📜 Лог бота (bot.log)</h2>
                <div class="flex gap-2 items-center flex-wrap">
                    <select id="logFilter" class="bg-slate-800 text-sm text-white px-3 py-1 rounded border border-slate-600" onchange="loadLogs()">
                        <option value="all">Все</option>
                        <option value="err">Ошибки</option>
                        <option value="warn">Warn</option>
                        <option value="skip">Skip</option>
                        <option value="info">Info</option>
                    </select>
                    <select id="logTail" class="bg-slate-800 text-sm text-white px-3 py-1 rounded border border-slate-600" onchange="loadLogs()">
                        <option value="200">200</option>
                        <option value="500">500</option>
                        <option value="2000">2000</option>
                    </select>
                    <button onclick="loadLogs()" class="bg-slate-700 hover:bg-slate-600 text-white text-sm py-1 px-3 rounded">Обновить</button>
                </div>
            </div>
            <div id="logView" class="terminal" style="height: 300px; color: #cbd5e1;">Лог не загружен</div>
            <div id="logInfo" class="text-xs text-slate-400 mt-2"></div>
        </div>

        <!-- Covers -->
        <div class="glass p-6 rounded-xl mb-8" id="covers">
            <div class="flex justify-between items-center mb-4 flex-wrap gap-2">
                <h2 class="text-lg font-semibold text-white">🖼 Обложки (static/covers)</h2>
                <div class="flex gap-2">
                    <button onclick="loadCovers()" class="bg-slate-700 hover:bg-slate-600 text-white text-sm py-1 px-3 rounded">Обновить</button>
                    <button onclick="cleanupCovers()" class="bg-red-700 hover:bg-red-600 text-white text-sm py-1 px-3 rounded">🧹 Почистить orphans</button>
                </div>
            </div>
            <div id="coversInfo" class="text-sm text-slate-300">Нажмите «Обновить»</div>
            <div id="coversList" class="text-xs text-slate-400 mt-2 max-h-40 overflow-y-auto"></div>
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
                                <th class="px-2 py-3"></th>
                            </tr>
                        </thead>
                        <tbody class="text-sm divide-y divide-slate-700/50">
                            {% for item in recent_items %}
                            <tr class="hover:bg-slate-800/50 transition" id="seen-{{ loop.index }}">
                                <td class="px-4 py-3 whitespace-nowrap">
                                    {% if item.startswith('steam:') %}<span class="bg-blue-900/50 text-blue-300 px-2 py-1 rounded text-xs border border-blue-700/50">Steam</span>
                                    {% elif item.startswith('epic-mystery') %}<span class="bg-slate-700 text-white px-2 py-1 rounded text-xs border border-slate-500">Epic Mystery</span>
                                    {% elif item.startswith('__sched') %}<span class="bg-yellow-900/50 text-yellow-300 px-2 py-1 rounded text-xs border border-yellow-700/50">Отложка</span>
                                    {% elif item.startswith('cheapshark:') %}<span class="bg-pink-900/50 text-pink-300 px-2 py-1 rounded text-xs border border-pink-700/50">CheapShark</span>
                                    {% elif item.startswith('vkplay:') %}<span class="bg-cyan-900/50 text-cyan-300 px-2 py-1 rounded text-xs border border-cyan-700/50">VK Play</span>
                                    {% elif item.startswith('giveaway_title:') %}<span class="bg-purple-900/50 text-purple-300 px-2 py-1 rounded text-xs border border-purple-700/50">Дедуп</span>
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
                                <td class="px-2 py-3">
                                    <button onclick='deleteSeen({{ item|tojson }}, "seen-{{ loop.index }}")' class="text-red-400 hover:text-red-300 text-xs" title="Удалить из seen">✕</button>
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
        function escapeHtml(s) {
            return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        }

        async function runCommand(action) {
            const term = document.getElementById('terminal');
            term.innerHTML = '> Запуск ' + action + '... Пожалуйста, подождите.';
            term.scrollTop = term.scrollHeight;
            try {
                const response = await fetch('/api/run/' + action);
                const data = await response.json();
                term.innerHTML = '> Результат выполнения: ' + action + '\\n\\n' + data.output;
                term.scrollTop = term.scrollHeight;
                if (action === 'dry-run' && data.preview) {
                    renderPreview(data.preview);
                }
            } catch (e) {
                term.innerHTML += '\\n\\n[Ошибка сети] ' + e.message;
            }
        }

        function renderPreview(posts) {
            const wrap = document.getElementById('dryrunPreview');
            const cards = document.getElementById('dryrunCards');
            if (!posts || !posts.length) {
                wrap.classList.add('hidden');
                return;
            }
            cards.innerHTML = posts.map(function(p) {
                const img = p.image
                    ? '<div class="text-xs text-slate-400 mt-1">🖼 ' + escapeHtml(p.image) + '</div>'
                    : '';
                const link = p.link
                    ? '<a href="' + escapeHtml(p.link) + '" target="_blank" class="text-blue-400 underline text-xs break-all">' + escapeHtml(p.link) + '</a>'
                    : '';
                const poll = p.poll
                    ? '<div class="text-xs text-purple-300 mt-1">📊 Опрос: ' + escapeHtml(p.poll) + '</div>'
                    : '';
                const when = p.when
                    ? '<div class="text-xs text-yellow-300 mt-1">🕒 ' + escapeHtml(p.when) + '</div>'
                    : '';
                return '<div class="glass p-4 rounded-xl">'
                    + '<div class="text-xs text-slate-400 mb-1">' + escapeHtml(p.rubric) + '</div>'
                    + '<pre class="text-sm text-slate-200 whitespace-pre-wrap break-words">' + escapeHtml(p.text) + '</pre>'
                    + img + link + poll + when
                    + '</div>';
            }).join('');
            wrap.classList.remove('hidden');
        }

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

        async function loadHealth() {
            try {
                const r = await fetch('/api/health');
                const h = await r.json();
                const status = document.getElementById('healthStatus');
                const banner = document.getElementById('healthBanner');
                const details = document.getElementById('healthDetails');
                const problems = document.getElementById('healthProblems');

                const colorMap = { ok: 'border-green-500', warning: 'border-yellow-500', error: 'border-red-500' };
                banner.className = 'glass rounded-xl p-4 mb-6 border-l-4 ' + (colorMap[h.status] || 'border-slate-500');

                status.textContent = h.status === 'ok' ? 'OK' : (h.status === 'warning' ? 'ВНИМАНИЕ' : 'ОШИБКА');
                status.className = 'text-lg font-semibold ' + (
                    h.status === 'ok' ? 'text-green-400' :
                    h.status === 'warning' ? 'text-yellow-400' : 'text-red-400'
                );

                details.innerHTML =
                    '<span>bot.db: ' + h.db_seen + ' seen / ' + h.db_posts + ' posts</span>' +
                    '<span>обложек: ' + h.covers_count + '</span>' +
                    '<span>ошибок в логе за сутки: ' + h.log_errors_24h + '</span>';

                if (h.problems && h.problems.length) {
                    problems.innerHTML = '⚠ ' + h.problems.map(escapeHtml).join(' • ');
                    problems.classList.remove('hidden');
                } else {
                    problems.classList.add('hidden');
                }
            } catch (e) {
                console.error('health fetch failed', e);
            }
        }

        async function loadLogs() {
            const tail = document.getElementById('logTail').value;
            const filt = document.getElementById('logFilter').value;
            const view = document.getElementById('logView');
            const info = document.getElementById('logInfo');
            view.textContent = 'Загрузка...';
            try {
                const r = await fetch('/api/logs?tail=' + tail + '&filter=' + filt);
                const d = await r.json();
                if (d.error) {
                    view.textContent = 'Ошибка: ' + d.error;
                    return;
                }
                if (!d.lines || !d.lines.length) {
                    view.textContent = '(пусто)';
                    info.textContent = 'Всего строк: ' + (d.total || 0);
                    return;
                }
                view.innerHTML = d.lines.map(function(l) {
                    const low = l.toLowerCase();
                    let cls = 'log-line';
                    if (low.indexOf('[err]') >= 0 || low.indexOf('traceback') >= 0) cls += ' log-err';
                    else if (low.indexOf('[warn]') >= 0) cls += ' log-warn';
                    else if (low.indexOf('[skip]') >= 0) cls += ' log-skip';
                    return '<div class="' + cls + '">' + escapeHtml(l) + '</div>';
                }).join('');
                view.scrollTop = view.scrollHeight;
                info.textContent = 'Показано ' + d.lines.length + ' из ' + (d.total || 0);
            } catch (e) {
                view.textContent = 'Ошибка сети: ' + e.message;
            }
        }

        async function loadCovers() {
            const info = document.getElementById('coversInfo');
            const list = document.getElementById('coversList');
            info.textContent = 'Загрузка...';
            try {
                const r = await fetch('/api/covers');
                const d = await r.json();
                if (d.error) { info.textContent = 'Ошибка: ' + d.error; return; }
                info.innerHTML = 'Всего: <b>' + d.total + '</b>, orphans: <b class="text-red-400">' + d.orphans + '</b>';
                if (d.files && d.files.length) {
                    list.innerHTML = d.files.slice(0, 50).map(function(f) {
                        const cls = f.orphan ? 'text-red-400' : 'text-slate-400';
                        return '<div class="' + cls + '">' + escapeHtml(f.name) + ' — ' + (f.size/1024).toFixed(1) + ' КБ' + (f.orphan ? ' [orphan]' : '') + '</div>';
                    }).join('') + (d.files.length > 50 ? '<div>…и ещё ' + (d.files.length - 50) + '</div>' : '');
                } else {
                    list.textContent = '(пусто)';
                }
            } catch (e) {
                info.textContent = 'Ошибка: ' + e.message;
            }
        }

        async function cleanupCovers() {
            if (!confirm('Удалить orphan-обложки из static/covers?')) return;
            try {
                const r = await fetch('/api/covers/cleanup', {method: 'POST'});
                const d = await r.json();
                alert(d.ok ? 'Готово' : ('Ошибка: ' + (d.error || '?')));
                loadCovers();
            } catch (e) { alert('Сеть: ' + e.message); }
        }

        async function dispatchWorkflow(name) {
            if (!confirm('Запустить workflow "' + name + '" на GitHub?')) return;
            try {
                const r = await fetch('/api/dispatch/' + name, {method: 'POST'});
                const d = await r.json();
                alert(d.ok ? 'Workflow запущен' : ('Ошибка: ' + (d.error || '?')));
            } catch (e) { alert('Сеть: ' + e.message); }
        }

        async function deleteSeen(key, rowId) {
            if (!confirm('Удалить ключ из seen?\\n\\n' + key)) return;
            try {
                const r = await fetch('/api/seen/delete', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({key: key})
                });
                const d = await r.json();
                if (d.ok) {
                    const row = document.getElementById(rowId);
                    if (row) row.remove();
                } else {
                    alert('Ошибка: ' + (d.error || '?'));
                }
            } catch (e) { alert('Сеть: ' + e.message); }
        }

        // Charts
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
                plugins: { legend: { position: 'right', labels: { color: '#cbd5e1' } } },
                cutout: '70%'
            }
        });

        // Auto-load on start
        loadHealth();
        loadCovers();
        loadLogs();
        setInterval(loadHealth, 30000);
    </script>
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


def _parse_dt(raw):
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _human_age(delta):
    sec = int(delta.total_seconds())
    d = sec // 86400
    h = (sec % 86400) // 3600
    if d:
        return f"{d} д {h} ч назад"
    if h:
        return f"{h} ч назад"
    m = sec // 60
    return f"{m} мин назад"


def _parse_dryrun_preview(output: str) -> list:
    """Парсит вывод dry-run в карточки."""
    posts, current = [], None
    for line in output.split("\n"):
        if line.startswith("[RUBRIC]"):
            if current:
                posts.append(current)
            current = {
                "rubric": line.replace("[RUBRIC] ", "").strip(),
                "text": [], "link": "", "image": "", "poll": "", "when": "",
            }
        elif line.startswith("=" * 20):
            continue
        elif current is not None:
            if line.startswith("[ATTACH]"):
                current["link"] = line.replace("[ATTACH] ", "").strip()
            elif line.startswith("[IMAGE]"):
                current["image"] = line.replace("[IMAGE] ", "").strip()
            elif line.startswith("[POLL]"):
                current["poll"] = line.replace("[POLL] ", "").strip()
            elif line.startswith("[info]") and ("отложк" in line or "сразу" in line):
                current["when"] = line.replace("[info] ", "").strip()
            else:
                current["text"].append(line)
    if current:
        posts.append(current)
    for p in posts:
        p["text"] = "\n".join(p["text"]).strip()
    return posts


# ============================ ROUTES ============================

@app.route("/")
def index():
    health = load_json_safe("health.json")
    ratings = load_json_safe("ratings_cache.json")

    seen = []
    if os.path.exists("bot.db"):
        try:
            conn = sqlite3.connect("bot.db")
            cur = conn.cursor()
            cur.execute("SELECT key FROM seen ORDER BY rowid DESC LIMIT 100")
            seen = [row[0] for row in cur.fetchall()]
            conn.close()
        except Exception:
            pass

    now = datetime.now(timezone.utc)
    last_run_dt = _parse_dt(health.get("last_run"))
    last_post_dt = _parse_dt(health.get("last_post"))

    last_run = (health.get("last_run", "Нет данных") or "Нет данных").replace("T", " ")[:16]
    last_post = (health.get("last_post", "Нет данных") or "Нет данных").replace("T", " ")[:16]
    last_post_source = health.get("last_post_source", "—")

    run_warning = last_run_dt is None or (now - last_run_dt) > timedelta(hours=24)
    post_warning = last_post_dt is not None and (now - last_post_dt) > timedelta(days=3)

    last_run_age = _human_age(now - last_run_dt) if last_run_dt else "нет данных"
    if last_post_dt is None:
        last_post_age = "нет данных"
    else:
        last_post_age = _human_age(now - last_post_dt)

    sources = []
    for item in seen:
        if item.startswith("steam:"):
            sources.append("Steam (скидки)")
        elif item.startswith("cheapshark:"):
            sources.append("CheapShark")
        elif item.startswith("vkplay:"):
            sources.append("VK Play")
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
        last_run=last_run, last_post=last_post,
        last_run_age=last_run_age, last_post_age=last_post_age,
        last_post_source=last_post_source,
        seen_count=len(seen), ratings_count=len(ratings),
        ratings=ratings, recent_items=seen,
        run_warning=run_warning, post_warning=post_warning,
        chart_data=chart_data,
    )


@app.route("/api/health")
def api_health():
    health = load_json_safe("health.json")
    now = datetime.now(timezone.utc)

    MAX_RUN_AGE_HOURS = int(os.environ.get("MAX_RUN_AGE_HOURS", "24"))
    MAX_POST_AGE_DAYS = int(os.environ.get("MAX_POST_AGE_DAYS", "3"))
    MAX_COVERS = int(os.environ.get("MAX_COVERS", "2000"))
    MAX_LOG_ERRORS_24H = int(os.environ.get("MAX_LOG_ERRORS_24H", "5"))

    problems = []
    status = "ok"

    def add_problem(msg, level="warning"):
        nonlocal status
        problems.append(msg)
        if level == "error":
            status = "error"
        elif status == "ok":
            status = level

    # last_run
    last_run = health.get("last_run")
    if not last_run:
        add_problem("нет last_run в health.json")
    else:
        dt = _parse_dt(last_run)
        if dt is None:
            add_problem("last_run не парсится")
        elif (now - dt) > timedelta(hours=MAX_RUN_AGE_HOURS):
            age_h = int((now - dt).total_seconds() // 3600)
            add_problem(f"бот не запускался {age_h} ч (порог {MAX_RUN_AGE_HOURS})", "error")

    # last_post
    last_post = health.get("last_post")
    if last_post:
        dt = _parse_dt(last_post)
        if dt and (now - dt) > timedelta(days=MAX_POST_AGE_DAYS):
            age_d = int((now - dt).total_seconds() // 86400)
            add_problem(f"последний пост {age_d} д назад (порог {MAX_POST_AGE_DAYS})", "error")

    # db
    db_seen = db_posts = 0
    db_last_post = None
    if not os.path.exists("bot.db"):
        add_problem("bot.db отсутствует")
    else:
        try:
            conn = sqlite3.connect("file:bot.db?mode=ro", uri=True)
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM seen")
            db_seen = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM published_posts")
            db_posts = cur.fetchone()[0]
            cur.execute("SELECT MAX(published_at) FROM published_posts")
            db_last_post = cur.fetchone()[0]
            conn.close()
            if db_seen == 0 and db_posts == 0:
                add_problem("bot.db пуст (seen=0, posts=0)")
        except Exception as e:
            add_problem(f"bot.db: {e}", "error")

    # covers
    covers_dir = os.environ.get("COVERS_DIR", "static/covers")
    covers_count = 0
    if os.path.isdir(covers_dir):
        try:
            files = [f for f in os.listdir(covers_dir)
                     if f.lower().endswith((".jpg", ".jpeg", ".png"))]
            covers_count = len(files)
            if covers_count > MAX_COVERS:
                add_problem(f"обложек слишком много ({covers_count})")
        except Exception:
            pass

    # log errors
    log_file = os.environ.get("BOT_LOG_FILE", "bot.log")
    log_errors_24h = 0
    if os.path.exists(log_file):
        try:
            cutoff = now - timedelta(hours=24)
            with open(log_file, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    ts_part = line[:19]
                    try:
                        ts = datetime.strptime(ts_part, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                    except Exception:
                        continue
                    if ts < cutoff:
                        continue
                    low = line.lower()
                    if ("[err]" in low or "traceback" in low
                            or "invalid access_token" in low
                            or "no access to call this method" in low
                            or "user authorization failed" in low):
                        log_errors_24h += 1
            if log_errors_24h >= MAX_LOG_ERRORS_24H:
                add_problem(f"{log_errors_24h} ошибок в bot.log за сутки")
        except Exception:
            pass

    return jsonify({
        "status": status,
        "problems": problems,
        "last_run": last_run,
        "last_post": last_post,
        "last_post_title": health.get("last_post_title"),
        "last_post_source": health.get("last_post_source"),
        "db_seen": db_seen,
        "db_posts": db_posts,
        "db_last_post": db_last_post,
        "covers_count": covers_count,
        "log_errors_24h": log_errors_24h,
        "thresholds": {
            "MAX_RUN_AGE_HOURS": MAX_RUN_AGE_HOURS,
            "MAX_POST_AGE_DAYS": MAX_POST_AGE_DAYS,
            "MAX_COVERS": MAX_COVERS,
            "MAX_LOG_ERRORS_24H": MAX_LOG_ERRORS_24H,
        },
    })


@app.route("/api/logs")
def api_logs():
    tail = int(request.args.get("tail", 200))
    filt = request.args.get("filter", "all")
    log_file = os.environ.get("BOT_LOG_FILE", "bot.log")
    if not os.path.exists(log_file):
        return jsonify({"lines": [], "total": 0, "info": "bot.log не найден"})
    try:
        with open(log_file, encoding="utf-8", errors="ignore") as f:
            all_lines = f.readlines()
        total = len(all_lines)
        lines = all_lines[-tail:]
        if filt == "err":
            lines = [l for l in lines if "[err]" in l.lower() or "traceback" in l.lower()]
        elif filt == "warn":
            lines = [l for l in lines if "[warn]" in l.lower()]
        elif filt == "skip":
            lines = [l for l in lines if "[skip]" in l.lower()]
        elif filt == "info":
            lines = [l for l in lines if "[info]" in l.lower()]
        return jsonify({"lines": [l.rstrip("\n") for l in lines], "total": total})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/run/<action>")
def run_action(action):
    try:
        if action == "dry-run":
            cmd = [sys.executable, "vk_giveaways_bot.py", "--dry-run"]
        elif action == "diag":
            cmd = [sys.executable, "diag.py"]
        elif action == "git-pull":
            cmd = ["git", "pull"]
        else:
            return jsonify({"output": "Неизвестная команда."})

        creation_flags = 0x08000000 if os.name == "nt" else 0
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            timeout=180, creationflags=creation_flags,
        )
        output = result.stdout + "\n" + result.stderr
        data = {"output": output if output.strip() else "Команда выполнена без вывода."}
        if action == "dry-run":
            data["preview"] = _parse_dryrun_preview(result.stdout)
        return jsonify(data)
    except Exception as e:
        return jsonify({"output": f"Ошибка при выполнении: {e}"})


@app.route("/api/dispatch/<name>", methods=["POST"])
def api_dispatch(name):
    if not GH_PAT:
        return jsonify({"ok": False, "error": "GH_PAT не задан в env"}), 400
    wf = WORKFLOW_MAP.get(name, name)
    url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/{wf}/dispatches"
    body = json.dumps({"ref": "main"}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": f"Bearer {GH_PAT}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return jsonify({"ok": True, "status": r.status})
    except urllib.error.HTTPError as e:
        return jsonify({"ok": False, "error": f"HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:300]}"}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/seen/delete", methods=["POST"])
def api_seen_delete():
    data = request.get_json(silent=True) or {}
    key = (data.get("key") or "").strip()
    if not key:
        return jsonify({"ok": False, "error": "key обязателен"}), 400
    try:
        conn = sqlite3.connect("bot.db")
        cur = conn.cursor()
        cur.execute("DELETE FROM seen WHERE key = ?", (key,))
        deleted = cur.rowcount
        conn.commit()
        conn.close()
        return jsonify({"ok": True, "deleted": deleted})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/covers")
def api_covers():
    covers_dir = os.environ.get("COVERS_DIR", "static/covers")
    if not os.path.isdir(covers_dir):
        return jsonify({"files": [], "orphans": 0, "total": 0,
                        "info": "директория не найдена"})
    try:
        files = sorted([f for f in os.listdir(covers_dir)
                        if f.lower().endswith((".jpg", ".jpeg", ".png"))])
        used = set()
        if os.path.exists("bot.db"):
            conn = sqlite3.connect("bot.db")
            cur = conn.cursor()
            cur.execute(
                "SELECT cover_file FROM published_posts "
                "WHERE cover_file IS NOT NULL AND cover_file != ''"
            )
            for (cf,) in cur.fetchall():
                used.add(os.path.basename(cf))
            conn.close()
        orphans = 0
        out = []
        for f in files:
            path = os.path.join(covers_dir, f)
            try:
                size = os.path.getsize(path)
            except Exception:
                size = 0
            is_orphan = f not in used
            if is_orphan:
                orphans += 1
            out.append({"name": f, "size": size, "orphan": is_orphan})
        return jsonify({"files": out, "total": len(files), "orphans": orphans})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/covers/cleanup", methods=["POST"])
def api_covers_cleanup():
    try:
        import vk_giveaways_bot as bot
        db = bot.SeenDB("bot.db")
        bot.cleanup_orphan_covers(db)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/price-history/<appid>")
def api_price_history(appid):
    try:
        conn = sqlite3.connect("bot.db")
        cur = conn.cursor()
        cur.execute(
            "SELECT min_price_cents, currency, last_updated "
            "FROM price_history WHERE appid = ?", (appid,)
        )
        row = cur.fetchone()
        conn.close()
        if not row:
            return jsonify({"error": "нет данных"}), 404
        return jsonify({
            "appid": appid,
            "min_price_cents": row[0],
            "currency": row[1],
            "last_updated": row[2],
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    print("=" * 60)
    print("🚀 АДМИН-ПАНЕЛЬ v5.18.1 ЗАПУЩЕНА!")
    print("👉 Открой в браузере: http://localhost:5000")
    print("⚠  Это localhost-панель, не выставляй её в интернет без авторизации.")
    print("   Для dispatch-кнопок задай GH_PAT в переменных окружения.")
    print("=" * 60)
    debug = os.environ.get("DASHBOARD_DEBUG", "0") in ("1", "true", "True")
    app.run(debug=debug, port=5000, threaded=True)