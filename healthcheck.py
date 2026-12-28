# -*- coding: utf-8 -*-
"""Health-check v5.18.0: проверяет, что бот жив и что-то публикует.

Запускается отдельным workflow (healthcheck.yaml) по cron в 10:00 МСК.
Читает health.json, bot.db, static/covers и (если есть) bot.log и:

  - если last_run старше MAX_RUN_AGE_HOURS — алерт «cron сломан»;
  - если last_post старше MAX_POST_AGE_DAYS — алерт «бот молчит»;
  - если bot.db пуст или последний пост в нём старше порога — алерт;
  - если обложек в static/covers больше MAX_COVERS — алерт о чистке;
  - если в bot.log за сутки >= MAX_LOG_ERRORS_24H ошибок — алерт.

Алерт уходит в личку админу ВК (VK_TOKEN / VK_ADMIN_ID) и дублируется
в Telegram (notify_tg, нужны TG_TOKEN + TG_ADMIN_ID/TG_CHAT_ID).

Exit code:
  0 — всё в порядке, либо проблема найдена и алерт успешно отправлен;
  1 — критическая ошибка самого скрипта.
"""
import json
import os
import random
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

HEALTH_FILE = "health.json"
DB_FILE = os.environ.get("DB_FILE", "bot.db")
LOG_FILE = os.environ.get("BOT_LOG_FILE", "bot.log")
COVERS_DIR = os.environ.get("COVERS_DIR", "static/covers")
VK_API_VERSION = "5.199"
UA = "Mozilla/5.0 (VK Health Check)"

MAX_RUN_AGE_HOURS = int(os.environ.get("MAX_RUN_AGE_HOURS", "24"))
MAX_POST_AGE_DAYS = int(os.environ.get("MAX_POST_AGE_DAYS", "3"))
MAX_COVERS = int(os.environ.get("MAX_COVERS", "2000"))
MAX_LOG_ERRORS_24H = int(os.environ.get("MAX_LOG_ERRORS_24H", "5"))


def vk_send(token: str, peer_id: int, message: str) -> bool:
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


def check_db(now: datetime) -> list:
    problems = list()
    if not os.path.exists(DB_FILE):
        problems.append(
            f"⚠️ HEALTH: {DB_FILE} отсутствует — бот ещё не запускался или база потеряна."
        )
        return problems

    try:
        conn = sqlite3.connect(f"file:{DB_FILE}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM seen")
        seen_count = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM published_posts")
        posts_count = cur.fetchone()[0]
        cur.execute("SELECT MAX(published_at) FROM published_posts")
        max_pub = cur.fetchone()[0]
        print(f"[info] bot.db: seen={seen_count}, published_posts={posts_count}, last_db_post={max_pub}")

        if posts_count == 0 and seen_count == 0:
            problems.append(
                "⚠️ HEALTH: bot.db пуст — бот не добавил ни одной записи. "
                "Проверь ленты и dry-run."
            )
        if max_pub:
            db_last = parse_dt(max_pub)
            if db_last and (now - db_last) > timedelta(days=MAX_POST_AGE_DAYS):
                problems.append(
                    f"⚠️ HEALTH: в bot.db последний пост {human_age(now - db_last)} назад — бот молчит."
                )
        conn.close()
    except sqlite3.Error as e:
        problems.append(f"⚠️ HEALTH: ошибка чтения {DB_FILE}: {e}")
    return problems


def check_covers() -> list:
    problems = list()
    if not os.path.isdir(COVERS_DIR):
        return problems
    try:
        files = [
            f for f in os.listdir(COVERS_DIR)
            if f.lower().endswith((".jpg", ".jpeg", ".png"))
        ]
        print(f"[info] covers: {len(files)} файлов в {COVERS_DIR}")
        if len(files) > MAX_COVERS:
            problems.append(
                f"⚠️ HEALTH: обложек слишком много ({len(files)}). Пора чистить {COVERS_DIR}."
            )
    except Exception as e:
        problems.append(f"⚠️ HEALTH: не удалось прочитать {COVERS_DIR}: {e}")
    return problems


def check_log_recent_errors(now: datetime) -> list:
    if not os.path.exists(LOG_FILE):
        return []
    errors = []
    cutoff = now - timedelta(hours=24)
    try:
        with open(LOG_FILE, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line:
                    continue
                ts_part = line[:19]
                try:
                    ts = datetime.strptime(ts_part, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                except Exception:
                    continue
                if ts < cutoff:
                    continue
                low = line.lower()
                if (
                    "[err]" in low
                    or "traceback" in low
                    or "invalid access_token" in low
                    or "no access to call this method" in low
                    or "user authorization failed" in low
                ):
                    errors.append(line[:200])
    except Exception:
        return []
    if len(errors) >= MAX_LOG_ERRORS_24H:
        return [
            f"⚠️ HEALTH: в {LOG_FILE} за сутки {len(errors)} ошибок. "
            f"Последняя: {errors[-1]}"
        ]
    return []


def main() -> int:
    token = os.environ.get("VK_TOKEN", "").strip()
    admin_raw = os.environ.get("VK_ADMIN_ID", "").strip()

    if not os.path.exists(HEALTH_FILE):
        print(
            f"[info] {HEALTH_FILE} отсутствует — health-check пропущен "
            f"(первый запуск после деплоя или файл не закоммичен)"
        )
        return 0

    try:
        with open(HEALTH_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"[warn] {HEALTH_FILE} не читается: {e} — пропускаю", file=sys.stderr)
        return 0

    now = datetime.now(timezone.utc)
    problems = list()

    # --- last_run ---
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

    # --- last_post ---
    last_post = parse_dt(data.get("last_post", ""))
    if last_post is None:
        if last_run and (now - last_run) > timedelta(hours=MAX_RUN_AGE_HOURS):
            problems.append(
                "⚠️ HEALTH: в health.json нет last_post, хотя бот уже сутки "
                "запускается. Проверь ленты и bot.db (diag.py)."
            )
        else:
            print("[info] last_post ещё не было — нормально для свежей установки")
    else:
        age = now - last_post
        title = data.get("last_post_title", "?")
        source = data.get("last_post_source", "?")
        print(
            f"[info] last_post: {last_post.isoformat()} "
            f"(возраст: {human_age(age)}; {source}: {title!r})"
        )
        if age > timedelta(days=MAX_POST_AGE_DAYS):
            problems.append(
                f"⚠️ HEALTH: последний пост был {human_age(age)} назад "
                f"(порог {MAX_POST_AGE_DAYS} д). "
                f"Источник: {source}, пост: {title!r}. "
                f"Проверь ленты, базу bot.db и diag.py."
            )

    # --- v5.18.0: дополнительные проверки ---
    problems.extend(check_db(now))
    problems.extend(check_covers())
    problems.extend(check_log_recent_errors(now))

    if not problems:
        print("[ok] health-check: всё в порядке")
        return 0

    for msg in problems:
        print(f"[alert] {msg}")

    if not token or not admin_raw:
        print(
            "[err] VK_TOKEN или VK_ADMIN_ID не заданы — алерт не отправлен",
            file=sys.stderr,
        )
        return 0

    try:
        admin_id = int(admin_raw)
    except ValueError:
        print(f"[err] VK_ADMIN_ID = {admin_raw!r} — не число", file=sys.stderr)
        return 0

    body = "\n\n".join(problems)

    ok_vk = vk_send(token, admin_id, body)
    if ok_vk:
        print("[ok] алерт отправлен в ВК")
    else:
        print("[err] не удалось отправить алерт в ВК", file=sys.stderr)

    # Дублируем в Telegram (нужны TG_TOKEN + TG_ADMIN_ID/TG_CHAT_ID)
    try:
        import notify_tg
        notify_tg.send_alert("🚨 HEALTH CHECK\n\n" + body)
    except Exception as e:
        print(f"[warn] не удалось отправить алерт в Telegram: {e}")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)