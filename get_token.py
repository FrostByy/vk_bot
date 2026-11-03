# -*- coding: utf-8 -*-
"""Получение пользовательского токена VK — два варианта.

Вариант A (legacy, самый простой):
    python get_token.py legacy
    → откройте ссылку, разрешите доступ, браузер попадёт на
      blank.html#access_token=... — скопируйте ЭТОТ адрес и
      запустите python get_token.py (скрипт вытащит токен сам).

Вариант B (VK ID с обменом кода):
    python get_token.py gen   → ссылка, разрешить доступ
    python get_token.py       → вставить адрес blank.html?code=...
"""
import base64
import hashlib
import json
import secrets
import ssl
import sys
import urllib.parse
import urllib.request

CLIENT_ID = "54868937"
REDIRECT_URI = "https://oauth.vk.com/blank.html"
SCOPES = "photos,wall,groups,offline"   # offline = токен без срока жизни
PKCE_FILE = "pkce.json"

SSL_CONTEXT = ssl._create_unverified_context()


def print_id_url(prompt: str):
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    with open(PKCE_FILE, "w", encoding="utf-8") as f:
        json.dump({"verifier": verifier}, f)
    url = "https://id.vk.com/authorize?" + urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPES.replace(",", " "),
        "state": "bot123",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    if prompt:
        url += "&prompt=" + prompt
    print("Вариант B (VK ID), ссылка:\n")
    print(url)


def stage_gen(prompt=""):
    print_id_url(prompt)
    print("\nPKCE-пара сохранена. Далее: get_token.py без аргумента.")


def stage_legacy():
    url = "https://oauth.vk.com/authorize?" + urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "display": "page",
        "scope": SCOPES,
        "response_type": "token",
        "v": "5.199",
        "state": "bot123",
    })
    print("Вариант A (legacy), ссылка:\n")
    print(url)
    print("\nРазрешите доступ, попадёте на blank.html#access_token=... — "
          "скопируйте адрес из адресной строки ЦЕЛИКОМ и запустите "
          "get_token.py без аргумента.")


def stage_exchange():
    raw = input("Вставьте полный адрес из адресной строки: ").strip()

    # 1) Явный токен из legacy-потока: blank.html#access_token=...
    frag = urllib.parse.parse_qs(urllib.parse.urlparse(raw).fragment)
    if "access_token" in frag:
        print("\nВАШ ТОКЕН:", frag["access_token"][0])
        print("Срок действия:", frag.get("expires_in", ["—"])[0], "секунд "
              "(0 = бессрочный, scope offline)")
        return

    # 2) Обмен кода (поток VK ID)
    with open(PKCE_FILE, encoding="utf-8") as f:
        verifier = json.load(f)["verifier"]
    q = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
    if "error" in q:
        print("VK вернул ошибку:", q.get("error_description", q["error"]))
        return
    code = (q.get("code") or [""])[0]
    device_id = (q.get("device_id") or [""])[0]
    if not code:
        print("В адресе нет ни access_token, ни code. Скопируйте адрес "
              "целиком.")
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
        with urllib.request.urlopen(req, timeout=30, context=SSL_CONTEXT) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read().decode("utf-8", "ignore"))
        return

    print(json.dumps(resp, indent=2, ensure_ascii=False))
    if "access_token" in resp:
        print("\nВАШ ТОКЕН:", resp["access_token"])


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "gen":
        stage_gen()
    elif arg == "genconsent":
        stage_gen("consent")
    elif arg == "legacy":
        stage_legacy()
    else:
        stage_exchange()

