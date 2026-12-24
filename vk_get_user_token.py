#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Получение пользовательского VK_USER_TOKEN с правами photos,wall,groups,offline."""
import base64
import hashlib
import json
import secrets
import urllib.parse
import urllib.request

CLIENT_ID = "54876735"
REDIRECT_URI = "https://oauth.vk.com/blank.html"
SCOPE = "photos wall groups offline"


def main():
    code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    code_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(code_verifier.encode()).digest()
    ).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    device_id = "vkbot_" + secrets.token_hex(8)

    params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPE,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
        "device_id": device_id,
    }
    url = "https://id.vk.com/authorize?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)

    print("1. Открой эту ссылку в браузере и разреши доступ:")
    print(url)
    print()
    print("2. После редиректа на blank.html скопируй из адресной строки ВЕСЬ URL")
    print("   (или только значения code и device_id) и вставь сюда:")

    raw = input("> ").strip()
    if not raw:
        print("Пусто — выходим.")
        return

    code = ""
    if raw.startswith("http"):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
        code = (q.get("code") or [""])[0]
        dev = (q.get("device_id") or [""])[0]
        if dev:
            device_id = dev
    elif "code=" in raw:
        code = raw.split("code=")[-1].split("&")[0]
        if "device_id=" in raw:
            device_id = raw.split("device_id=")[-1].split("&")[0]
    else:
        code = raw

    if not code:
        print("Не удалось найти code в введённой строке.")
        return

    body = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": code_verifier,
        "client_id": CLIENT_ID,
        "device_id": device_id,
        "redirect_uri": REDIRECT_URI,
    }
    req = urllib.request.Request(
        "https://id.vk.com/oauth2/auth",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read())
    except Exception as e:
        print("Ошибка обмена code:", e)
        return

    if "access_token" not in resp:
        print("ВК не выдал access_token:", resp)
        return

    token = resp["access_token"]
    refresh = resp.get("refresh_token", "")
    dev_id = resp.get("device_id", device_id)

    # Проверим права
    try:
        u = "https://api.vk.com/method/account.getAppPermissions?access_token=" + urllib.parse.quote(token) + "&v=5.199"
        with urllib.request.urlopen(u, timeout=15) as r:
            perm = json.loads(r.read())
        scope_mask = perm.get("response", 0)
        has_photos = bool(scope_mask & 4)
    except Exception as e:
        scope_mask = None
        has_photos = False
        print("[warn] не удалось проверить права:", e)

    print()
    print("=== СОХРАНИ ЭТИ ЗНАЧЕНИЯ ===")
    print("VK_USER_TOKEN=" + token)
    print("VK_REFRESH_TOKEN=" + refresh)
    print("VK_DEVICE_ID=" + dev_id)
    print("scope =", scope_mask, "| photos:", has_photos)

    with open("vk_user_tokens.txt", "w", encoding="utf-8") as f:
        f.write("VK_USER_TOKEN=" + token + "\n")
        f.write("VK_REFRESH_TOKEN=" + refresh + "\n")
        f.write("VK_DEVICE_ID=" + dev_id + "\n")
    print("Также сохранено в vk_user_tokens.txt")


if __name__ == "__main__":
    main()