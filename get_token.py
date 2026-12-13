# -*- coding: utf-8 -*-
"""Получение пользовательского токена VK ID (приложение Giveaways Bot).

    python get_token.py gen   → ссылка, разрешить доступ,
                                браузер попадёт на example.com/auth?code=...
    python get_token.py       → вставить этот адрес целиком — получишь токен.
"""
import base64
import hashlib
import json
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

CLIENT_ID = "54876735"
REDIRECT_URI = "https://example.com/auth"
SCOPES = "wall photos groups offline"     # offline = токен без срока жизни
PKCE_FILE = "pkce.json"

# SSL_CONTEXT удален: проверка сертификатов id.vk.com обязательна.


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
        "scope": SCOPES,
        "state": "bot123",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    if prompt:
        url += "&prompt=" + prompt
    print("VK ID, ссылка:\n")
    print(url)


def stage_gen(prompt=""):
    print_id_url(prompt)
    print("\nPKCE-пара сохранена. Далее: get_token.py без аргумента.")


def stage_exchange():
    raw = input("Вставьте полный адрес из адресной строки: ").strip()

    q = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
    if "error" in q:
        print("VK вернул ошибку:", q.get("error_description", q["error"]))
        return
    code = (q.get("code") or [""])[0]
    device_id = (q.get("device_id") or [""])[0]
    if not code:
        print("В адресе нет code. Скопируйте адрес ЦЕЛИКОМ.")
        return

    with open(PKCE_FILE, encoding="utf-8") as f:
        verifier = json.load(f)["verifier"]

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
        # context=SSL_CONTEXT удален — используется безопасное соединение по умолчанию
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read().decode("utf-8", "ignore"))
        return

    print(json.dumps(resp, indent=2, ensure_ascii=False))
    if "access_token" in resp:
        print("\n" + "="*50)
        print("УСПЕХ! СОХРАНИТЕ ЭТИ ДАННЫЕ В GITHUB SECRETS:")
        print("="*50)
        print(f"\n1. VK_TOKEN_USER (пользовательский токен):\n{resp['access_token']}")
        
        if "refresh_token" in resp:
            print(f"\n2. VK_REFRESH_TOKEN (для авто-обновления):\n{resp['refresh_token']}")
        if device_id:
            print(f"\n3. VK_DEVICE_ID:\n{device_id}")
        print("\nТакже можете вставить access_token в локальный run_bot.bat (VK_USER_TOKEN).")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "gen":
        stage_gen()
    elif arg == "genconsent":
        stage_gen("consent")
    else:
        stage_exchange()