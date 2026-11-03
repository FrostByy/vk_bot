# -*- coding: utf-8 -*-
"""Получение пользовательского токена VK через VK ID с PKCE.

Этап 1:  python get_token.py gen
         печатает ссылку авторизации, сохраняет PKCE-пару в pkce.json.
         Откройте ссылку, подтвердите доступ.

Этап 2:  python get_token.py
         вставьте ПОЛНЫЙ адрес, на который вас перебросило
         (он начинается с https://oauth.vk.com/blank.html?...)
         — скрипт обменяет код на токен и напечатает его.
"""
import base64
import hashlib
import json
import secrets
import sys
import urllib.parse
import urllib.request

CLIENT_ID = "54868937"
REDIRECT_URI = "https://oauth.vk.com/blank.html"
SCOPES = "photos wall groups"  # если VK ругнётся на scope — попробуйте "photos,wall,groups"
PKCE_FILE = "pkce.json"


def stage_gen():
    verifier = secrets.token_urlsafe(64)  # 43-128 символов по стандарту PKCE
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    with open(PKCE_FILE, "w", encoding="utf-8") as f:
        json.dump({"verifier": verifier}, f)
    url = "https://id.vk.com/authorize?" + urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPES,
        "state": "bot123",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "login",
    })
    print("Откройте ссылку, подтвердите доступ:\n")
    print(url)
    print("\nPKCE-пара сохранена. Затем запустите скрипт без аргумента gen.")


def stage_exchange():
    with open(PKCE_FILE, encoding="utf-8") as f:
        verifier = json.load(f)["verifier"]
    raw = input("Вставьте полный адрес из адресной строки: ").strip()
    q = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
    if "error" in q:
        print("VK вернул ошибку:", q.get("error_description", q["error"]))
        return
    code = (q.get("code") or [""])[0]
    device_id = (q.get("device_id") or [""])[0]
    if not code:
        print("В адресе нет code. Скопируйте адрес целиком — он начинается "
              "с https://oauth.vk.com/blank.html?code=...")
        return

    body = {
        "grant_type": "authorization_code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "code": code,
        "code_verifier": verifier,
        "state": "bot123",
    }
    if device_id:
        body["device_id"] = device_id

    req = urllib.request.Request(
        "https://id.vk.com/oauth2/auth",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read().decode("utf-8", "ignore"))
        return

    print(json.dumps(resp, indent=2, ensure_ascii=False))
    if "access_token" in resp:
        print("\nВАШ ТОКЕН:", resp["access_token"])


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "gen":
        stage_gen()
    else:
        stage_exchange()
