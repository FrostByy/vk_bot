#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Обменивает VK_REFRESH_TOKEN на свежий access-токен и запускает бота.

Новый refresh-токен сохраняется в vk_refresh_new.txt — шаг
Rotate refresh token в Actions обновит им секрет VK_REFRESH_TOKEN.
Локально бота запускать НЕ через этот файл, а напрямую:
  vk_giveaways_bot.py --dry-run
"""
import json
import os
import runpy
import sys
import urllib.request

CLIENT_ID = "54876735"
BOT_FILE = "vk_giveaways_bot.py"
RT_FILE = "vk_refresh_new.txt"


def _alert(msg: str):
    print("[alert]", msg)
    try:
        import notify_tg
        notify_tg.send_alert(msg)
    except Exception as e:
        print("[warn] не удалось отправить алерт в Telegram:", e)


def refresh_access_token(refresh_token: str, device_id: str) -> dict:
    body = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": CLIENT_ID,
    }
    if device_id:
        body["device_id"] = device_id
    req = urllib.request.Request(
        "https://id.vk.com/oauth2/auth",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main():
    refresh_token = os.environ.get("VK_REFRESH_TOKEN", "").strip()
    if not refresh_token:
        print("[warn] VK_REFRESH_TOKEN не задан — бот пойдёт с текущим VK_USER_TOKEN")
    else:
        device_id = os.environ.get("VK_DEVICE_ID", "").strip()
        try:
            resp = refresh_access_token(refresh_token, device_id)
        except Exception as e:
            print("[warn] обмен refresh-токена не удался:", e,
                  "— бот пойдёт с текущим VK_USER_TOKEN")
            _alert(
                f"⚠️ VK refresh не удался: {e}. "
                f"Проверь VK_REFRESH_TOKEN и VK_DEVICE_ID в секретах."
            )
        else:
            token = resp.get("access_token")
            if token:
                os.environ["VK_USER_TOKEN"] = token
                print("[ok] свежий access-токен получен под текущий IP")
                new_rt = resp.get("refresh_token")
                if new_rt and new_rt != refresh_token:
                    with open(RT_FILE, "w", encoding="utf-8") as f:
                        f.write(new_rt)
                    print("[ok] новый refresh-токен сохранён в", RT_FILE)
                elif new_rt:
                    print("[info] refresh-токен не изменился — секрет трогать не нужно")
                else:
                    print("[warn] ВК не выдал новый refresh-токен — секрет останется прежним")
                    _alert(
                        "⚠️ VK не выдал новый refresh-токен. "
                        "После истечения access-токена бот может перестать публиковать."
                    )
            else:
                desc = resp.get("error_description") or str(resp)
                print("[warn] ВК не дал access_token:", desc)
                _alert(f"⚠️ VK не дал access_token: {desc}")

    runpy.run_path(BOT_FILE, run_name="__main__")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        _alert(f"🚨 vk_refresh_launcher упал: {type(e).__name__}: {e}")
        sys.exit(1)