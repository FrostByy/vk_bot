#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
notify_vk.py — алерт о падении бота в личку админу через сообщения сообщества.

Подключение в боте (в самом низу vk_giveaways_bot.py):

    if __name__ == "__main__":
        try:
            main()
        except Exception as _e:
            try:
                import notify_vk
                notify_vk.alert_crash(_e)
            except Exception:
                pass
            raise

Требует переменные окружения:
  VK_TOKEN     — ключ доступа сообщества (права: Управление сообществом +
                 Сообщения сообщества; в Actions берётся из GitHub Secrets)
  VK_ADMIN_ID  — числовой ID админа, кому шлётся алерт

Если что-то из этого не задано — модуль молчит и ничего не ломает.

Локальная проверка (PowerShell):
  $env:VK_TOKEN = "ключ_сообщества"
  $env:VK_ADMIN_ID = "ваш_id"
  python notify_vk.py "тест алерта"

ВАЖНО: сообщество может писать пользователю только ПОСЛЕ того, как
пользователь сам написал сообществу первым. Откройте диалог с сообществом
и отправьте любое сообщение — после этого алерты гарантированно доходят.

v5.13.4: добавлены повторные попытки при сетевых сбоях и ошибках VK (6, 10).
Безопасно, так как messages.send использует random_id.
"""

import os
import sys
import json
import time
import traceback
import urllib.request
import urllib.error
import urllib.parse

VK_API_URL = "https://api.vk.com/method/"
VK_API_VERSION = "5.199"


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def configured() -> bool:
    return bool(_env("VK_TOKEN") and _env("VK_ADMIN_ID"))


def run_url() -> str:
    """Ссылка на упавший прогон в GitHub Actions (если запущен там)."""
    server = _env("GITHUB_SERVER_URL")
    repo = _env("GITHUB_REPOSITORY")
    run_id = _env("GITHUB_RUN_ID")
    if server and repo and run_id:
        return f"{server}/{repo}/actions/runs/{run_id}"
    return ""


def send(text: str) -> bool:
    """Шлёт сообщение админу от имени сообщества. True — доставлено.
    Ретраит сетевые ошибки и VK коды 6/10, так как random_id защищает от дублей."""
    token, admin = _env("VK_TOKEN"), _env("VK_ADMIN_ID")
    if not token or not admin:
        print("[alert] VK_TOKEN или VK_ADMIN_ID не заданы — алерт не отправлен.")
        return False
    
    params = {
        "access_token": token,
        "v": VK_API_VERSION,
        "user_id": admin,
        "message": text[:3900],
        "random_id": str(time.time_ns()),  # защита от дублей ВК
    }

    for attempt in range(1, 4):
        req = urllib.request.Request(
            VK_API_URL + "messages.send",
            data=urllib.parse.urlencode(params).encode(),
            headers={"User-Agent": "VK Giveaways Bot"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                resp = json.loads(r.read())
            if "error" in resp:
                err = resp["error"]
                code = err.get("error_code")
                msg = err.get("error_msg", str(err))
                if code in (6, 10) and attempt < 3:
                    print(f"[alert] VK API {code}: {msg} — повтор {attempt}/3")
                    time.sleep(2 ** attempt)
                    continue
                print(f"[alert] не отправлен: {msg}")
                return False
            print("[alert] отправлен: сообщение доставлено админу")
            return True
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                print(f"[alert] сбой сети ({e}) — повтор {attempt}/3")
                time.sleep(2 ** attempt)
                continue
            print(f"[alert] не отправлен (сеть/API): {e}")
            return False
    return False


def alert_crash(exc: BaseException) -> None:
    """Собирает сводку о падении и отправляет админу. Сбои отправки
    не бросают исключений — после алерта бот всё равно честно упадёт."""
    try:
        tb = traceback.format_exception(type(exc), exc, exc.__traceback__)
        last = "\n".join(tb[-2:]).strip() if tb else str(exc)
        msg = (
            "❌ Бот упал при прогоне\n"
            f"Когда: {time.strftime('%d.%m.%Y %H:%M:%S')}\n"
            f"Ошибка: {type(exc).__name__}: {exc}\n\n"
            f"{last[:1200]}"
        )
        url = run_url()
        if url:
            msg += f"\n\nЛог прогона: {url}"
        else:
            msg += "\n\n(локальный запуск — полный лог в консоли)"
        send(msg)
    except Exception as e:
        print(f"[alert] сбой при сборке алерта (не критично): {e}")


def report_error() -> None:
    """Псевдоним для вызова внутри except: берёт активное исключение сам."""
    exc = sys.exc_info()[1]
    if exc is not None:
        alert_crash(exc)


if __name__ == "__main__":
    text = " ".join(sys.argv[1:]).strip() or "тест алерта"
    if not configured():
        print("[alert] VK_TOKEN или VK_ADMIN_ID не заданы — алерт не отправлен.")
        print("Задайте переменные окружения, например (PowerShell):")
        print('  $env:VK_TOKEN = "ключ_сообщества"')
        print('  $env:VK_ADMIN_ID = "206906140"')
    else:
        send(text)