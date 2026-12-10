"""Yerel Keycloak'tan bir test kullanıcısının erişim token'ını alır.

Yalnızca yerel geliştirme içindir. Token'ı parolayla alır, bu yüzden Keycloak'ta
codit-dev istemcisinin açık olması gerekir (.env: KEYCLOAK_DEV_CLIENT_ENABLED=true).
Parola .env'deki KEYCLOAK_TEST_USER_PASSWORD'dan okunur, ekrana yazılmaz.

Kullanım (repo kökünden):
    uv run python scripts/keycloak_token.py              # kullanici@codit.test'in token'ı
    uv run python scripts/keycloak_token.py --user admin # admin@codit.test'in token'ı
    uv run python scripts/keycloak_token.py --claims     # token'ın içindeki bilgiler
"""

import argparse
import base64
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

# Parola değil, adres. ruff adında "TOKEN" geçtiği için parola sanıyor.
TOKEN_URL = "http://127.0.0.1:8080/realms/codit/protocol/openid-connect/token"  # noqa: S105
CLIENT_ID = "codit-dev"
USERS = {"kullanici": "kullanici@codit.test", "admin": "admin@codit.test"}
ENV_FILE = Path(__file__).parents[1] / ".env"


def read_env_value(env_file: Path, name: str) -> str:
    """.env dosyasından tek bir değeri okur. Değer yoksa anlaşılır bir hatayla durur."""
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, separator, value = line.partition("=")
            if separator and key.strip() == name:
                return value.strip()
    raise SystemExit(f"{env_file} dosyasında {name} yok. Örneği .env.example'da.")


def request_token(username: str, password: str) -> str:
    """Keycloak'tan parolayla erişim token'ı ister."""
    body = urllib.parse.urlencode(
        {
            "grant_type": "password",
            "client_id": CLIENT_ID,
            "username": username,
            "password": password,
        }
    ).encode()
    try:
        with urllib.request.urlopen(TOKEN_URL, data=body, timeout=10) as response:
            answer: dict[str, Any] = json.load(response)
    except urllib.error.HTTPError as error:
        detail = json.load(error).get("error_description", error.reason)
        raise SystemExit(
            f"Keycloak token vermedi: {detail}. "
            "codit-dev kapalıysa infra/README.md'deki Keycloak bölümüne bak."
        ) from None
    except urllib.error.URLError:
        raise SystemExit(
            "Keycloak'a bağlanılamadı. Açmak için: docker compose --profile auth up -d"
        ) from None
    token: str = answer["access_token"]
    return token


def decode_claims(token: str) -> dict[str, Any]:
    """Token'ın içindeki bilgileri okunur hale getirir.

    İmzayı doğrulamaz. Yalnızca token'da ne yazdığını görmek içindir, servisler
    token'ı böyle değil, imzasını doğrulayarak okur.
    """
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    claims: dict[str, Any] = json.loads(base64.urlsafe_b64decode(payload))
    return claims


def main() -> None:
    parser = argparse.ArgumentParser(description="Yerel Keycloak'tan test token'ı alır.")
    parser.add_argument("--user", choices=sorted(USERS), default="kullanici")
    parser.add_argument("--claims", action="store_true", help="token yerine içindeki bilgileri yaz")
    args = parser.parse_args()

    password = read_env_value(ENV_FILE, "KEYCLOAK_TEST_USER_PASSWORD")
    token = request_token(USERS[args.user], password)
    if args.claims:
        sys.stdout.write(json.dumps(decode_claims(token), indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(token + "\n")


if __name__ == "__main__":
    main()
