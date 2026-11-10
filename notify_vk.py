# -*- coding: utf-8 -*-
"""notify_vk.py — модуль алертов от бота админу через личку сообщества ВК.

Принципы:
- Никогда не падает сам: любая ошибка алерта лишь печатается в лог, бот продолжает работать.
- Работает только если заданы секреты VK_TOKEN и VK_ADMIN_ID; иначе тихо пропускает.
"""

import json
import os
import time
import traceback
import urllib.parse
import urllib.request

API_URL = "https://api.vk.com/method/"
API_VERSION = "5.199"


def _call(method: str, params: dict):
    """Один вызов VK API. Возвращает response или кидает RuntimeError с текстом ошибки."""
    params = dict(params)
    params["access_token"] = os.environ.get("VK_TOKEN", "")
    params["v"] = API_VERSION
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(API_URL + method, data=data)
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if "error" in payload:
        err = payload["error"]
        raise RuntimeError(
            f"VK error {err.get('error_code')}: {err.get('error_msg')}"
        )
    return payload.get("response")


def _run_link() -> str:
    """Ссылка на упавший прогон в GitHub Actions (если переменные окружения есть)."""
    repo = os.environ.get("GITHUB_REPOSITORY")
    run_id = os.environ.get("GITHUB_RUN_ID")
    if repo and run_id:
        return f"https://github.com/{repo}/actions/runs/{run_id}"
    return ""


def send_admin_alert(text: str) -> bool:
    """Шлёт сообщение админу от имени сообщества. Возвращает True, если отправилось."""
    token = os.environ.get("VK_TOKEN", "")
    admin_id = os.environ.get("VK_ADMIN_ID", "")

    # Локальный запуск без секретов: молча пропускаем (не мешает dry-run).
    if not token or not admin_id:
        print("[alert] VK_TOKEN или VK_ADMIN_ID не заданы — алерт не отправлен.")
        return False

    # Лимит ВК на длину сообщения — 4096 символов, обрезаем с запасом.
    if len(text) > 3900:
        text = text[:3900] + "\n…(обрезано)"

    try:
        _call(
            "messages.send",
            {
                "user_id": admin_id,
                "random_id": int(time.time() * 1000) % 10**9,
                "message": text,
                "dont_parse_links": "1",
            },
        )
        return True
    except Exception as e:
        # Алерт не должен ронять бот и не должен зациклиться на собственных ошибках.
        print(f"[alert] не удалось отправить алерт: {e}")
        return False


def alert_crash(exc: BaseException) -> bool:
    """Формирует и отправляет отчёт о падении: дата, ошибка, стек, ссылка на прогон."""
    stamp = time.strftime("%d.%m.%Y %H:%M %Z") or ""
    parts = [
        "❌ Бот упал",
        f"Когда: {stamp}",
        "",
        f"Ошибка: {exc}",
        "",
        "Стек:",
        traceback.format_exc(),
    ]
    link = _run_link()
    if link:
        parts += ["", f"Лог запуска: {link}"]
    return send_admin_alert("\n".join(parts))


if __name__ == "__main__":
    # Ручная проверка: python notify_vk.py "тест"
    import sys

    msg = sys.argv[1] if len(sys.argv) > 1 else "🔔 Тестовый алерт от бота"
    ok = send_admin_alert(msg)
    print("Отправлено" if ok else "Не отправлено (см. лог выше)")
