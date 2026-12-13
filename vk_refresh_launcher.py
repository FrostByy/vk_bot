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
import urllib.request

CLIENT_ID = "54876735"
BOT_FILE = "vk_giveaways_bot.py"
RT_FILE = "vk_refresh_new.txt"
# SSL_CONTEXT удалён: проверка сертификата id.vk.com обязательна.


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
    # Проверка SSL включена по умолчанию — это безопасно.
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
            else:
                print("[warn] ВК не дал access_token:",
                      resp.get("error_description", resp))

    runpy.run_path(BOT_FILE, run_name="__main__")


if __name__ == "__main__":
    main()