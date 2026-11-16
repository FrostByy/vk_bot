# -*- coding: utf-8 -*-
"""Health-check: проверяет, что бот жив и что-то публикует.

Запускается отдельным workflow (healthcheck.yaml) по cron в 10:00 МСК.
Читает health.json и:

  - если last_run старше MAX_RUN_AGE_HOURS — алерт «cron сломан»;
  - если last_post старше MAX_POST_AGE_DAYS — алерт «бот молчит».

Алерт уходит в личку админу ВК (VK_TOKEN / VK_ADMIN_ID).

Self-contained: НЕ зависит от notify_vk.py — чтобы алерт дошёл, даже если
основной код бота сломан полностью. Это принципиально: health-check не
должен падать вместе с тем, что он проверяет.

v5.13.4: добавлены повторные попытки при отправке алерта (сеть, 6, 10).

Exit code:
  0 — всё в порядке (или health.json отсутствует — первый запуск);
  1 — есть проблема (алерт отправлен или не смог отправиться).

Переменные окружения:
  VK_TOKEN     — ключ доступа сообщества (для messages.send)
  VK_ADMIN_ID  — числовой ID админа для алертов

Запуск:
  python healthcheck.py
"""
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

HEALTH_FILE = "health.json"
VK_API_VERSION = "5.199"
UA = "Mozilla/5.0 (VK Health Check)"

# Пороги «молчания». Поменял — перепроверь, что алерты не станут шумом.
MAX_RUN_AGE_HOURS = 24
MAX_POST_AGE_DAYS = 3


def vk_send(token: str, peer_id: int, message: str) -> bool:
    """Отправляет сообщение в личку админу от имени сообщества.
    Возвращает True при успехе, False при любой ошибке (не бросает).
    Ретраит сетевые ошибки и VK коды 6/10."""
    params = {
        "access_token": token,
        "v": VK_API_VERSION,
        "peer_id": peer_id,
        "message": message,
        "random_id": random.randint(1, 2**31 - 1),
        "from_group": 1,
    }

    for attempt in range(1, 4):
        req = urllib.request.Request(
            "https://api.vk.com/method/messages.send",
            data=urllib.parse.urlencode(params).encode(),
            headers={"User-Agent": UA},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                resp = json.loads(r.read())
            if "error" in resp:
                err = resp["error"]
                code = err.get("error_code")
                msg = err.get("error_msg", str(err))
                if code in (6, 10) and attempt < 3:
                    print(f"[err] VK API {code}: {msg} — повтор {attempt}/3",
                          file=sys.stderr)
                    time.sleep(2 ** attempt)
                    continue
                print(f"[err] VK API: {msg}", file=sys.stderr)
                return False
            return True
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                print(f"[err] VK API (сеть): {e} — повтор {attempt}/3",
                      file=sys.stderr)
                time.sleep(2 ** attempt)
                continue
            print(f"[err] VK API (сеть): {e}", file=sys.stderr)
            return False
    return False


def parse_dt(s: str):
    """ISO 8601 → aware datetime в UTC. None при ошибке."""
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def human_age(delta: timedelta) -> str:
    seconds = int(delta.total_seconds())
    days = seconds // 86400
    hours = (seconds % 86400) // 3600
    if days:
        return f"{days} д {hours} ч"
    return f"{hours} ч"


def main() -> int:
    token = os.environ.get("VK_TOKEN", "").strip()
    admin_raw = os.environ.get("VK_ADMIN_ID", "").strip()

    if not os.path.exists(HEALTH_FILE):
        print(f"[info] {HEALTH_FILE} отсутствует — health-check пропущен "
              f"(первый запуск после деплоя или файл не закоммичен)")
        return 0

    try:
        with open(HEALTH_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"[warn] {HEALTH_FILE} не читается: {e} — пропускаю", file=sys.stderr)
        return 0

    now = datetime.now(timezone.utc)
    problems = list()

    # --- last_run: бот вообще запускается? ---
    last_run = parse_dt(data.get("last_run", ""))
    if last_run is None:
        problems.append(
            "⚠️ HEALTH: в health.json нет last_run — бот ни разу не отмечался. "
            "Проверь workflow \"Run bot\" и ротацию токена."
        )
    else:
        age = now - last_run
        print(f"[info] last_run: {last_run.isoformat()} (возраст: {human_age(age)})")
        if age > timedelta(hours=MAX_RUN_AGE_HOURS):
            problems.append(
                f"⚠️ HEALTH: бот не запускался {human_age(age)} "
                f"(порог {MAX_RUN_AGE_HOURS} ч). "
                f"Проверь cron/workflow \"Run bot\" в GitHub Actions."
            )

    # --- last_post: бот публикует? ---
    last_post = parse_dt(data.get("last_post", ""))
    if last_post is None:
        # Если бот только что поставлен и ещё ни разу не постил —
        # это нормально. Но если last_run есть и старше суток — подозрительно.
        if last_run and (now - last_run) > timedelta(hours=MAX_RUN_AGE_HOURS):
            problems.append(
                "⚠️ HEALTH: в health.json нет last_post, хотя бот уже сутки "
                "запускается. Проверь ленты и seen.json (diag.py)."
            )
        else:
            print("[info] last_post ещё не было — нормально для свежей установки")
    else:
        age = now - last_post
        title = data.get("last_post_title", "?")
        source = data.get("last_post_source", "?")
        print(f"[info] last_post: {last_post.isoformat()} "
              f"(возраст: {human_age(age)}; {source}: {title!r})")
        if age > timedelta(days=MAX_POST_AGE_DAYS):
            problems.append(
                f"⚠️ HEALTH: последний пост был {human_age(age)} назад "
                f"(порог {MAX_POST_AGE_DAYS} д). "
                f"Источник: {source}, пост: {title!r}. "
                f"Проверь ленты, seen.json и diag.py."
            )

    if not problems:
        print("[ok] health-check: всё в порядке")
        return 0

    # --- алертим в ВК ---
    for msg in problems:
        print(f"[alert] {msg}")

    if not token or not admin_raw:
        print("[err] VK_TOKEN или VK_ADMIN_ID не заданы — алерт не отправлен",
              file=sys.stderr)
        return 1
    try:
        admin_id = int(admin_raw)
    except ValueError:
        print(f"[err] VK_ADMIN_ID = {admin_raw!r} — не число", file=sys.stderr)
        return 1

    body = "\n\n".join(problems)
    ok = vk_send(token, admin_id, body)
    if ok:
        print("[ok] алерт отправлен в ВК")
    else:
        print("[err] не удалось отправить алерт", file=sys.stderr)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        import traceback
        traceback.print_exc()
        sys.exit(1)