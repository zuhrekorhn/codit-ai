"""Gerçek Keycloak'ın giriş sayfalarında gezen küçük tarayıcı. Yalnızca tests/keycloak kullanır.

Sayfayı JavaScript çalıştırmadan okur, formu doldurup gönderir ve dönüş adresindeki kodu token'a
çevirir. Panelin ve sitenin sunucusunun yaptığı işi yapar.
"""

import base64
import hashlib
import hmac
import html
import json
import re
import secrets
import struct
import time
import urllib.parse
from typing import Any

import httpx2

CALLBACKS = {
    "codit-web": "http://localhost:3000/auth/callback",
    "codit-admin": "http://localhost:3002/auth/callback",
}
CLIENT_SECRET = "deneme-istemci-sirri"


def phone_code(secret: str, *, step: int = 0) -> str:
    """Telefon uygulamasının gösterdiği 6 haneli kod (RFC 6238). step=-1 bir önceki koddur."""
    counter = struct.pack(">Q", int(time.time()) // 30 + step)
    digest = hmac.new(secret.encode(), counter, hashlib.sha1).digest()
    offset = digest[-1] & 15
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def claims_of(token: str) -> dict[str, Any]:
    payload = token.split(".")[1]
    return dict(json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))))


class LoginBrowser:
    """Bir tarayıcı profili. Çerezleri kendi tutar, çünkü Keycloak 127.0.0.1'de Secure çerez yazar
    ve httpx2 onu düz HTTP'de geri göndermez. Gerçek tarayıcı gönderir."""

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url
        self._http = httpx2.Client(timeout=30)
        self._cookies: dict[str, str] = {}
        self._client_id = ""
        self._verifier = ""
        self._page = ""
        # Keycloak kullanıcıyı uygulamaya geri yolladıysa dönüş adresi.
        self.returned_to: str | None = None

    def open_login(self, client_id: str, **params: str) -> None:
        self._client_id, self._verifier = client_id, secrets.token_urlsafe(48)
        digest = hashlib.sha256(self._verifier.encode()).digest()
        query = {
            "client_id": client_id,
            "redirect_uri": CALLBACKS[client_id],
            "response_type": "code",
            "scope": "openid",
            "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
            "code_challenge_method": "S256",
            **params,
        }
        self.open(f"/realms/codit/protocol/openid-connect/auth?{urllib.parse.urlencode(query)}")

    def open(self, url: str) -> None:
        self._follow("GET", url)

    def open_forgot_password(self) -> None:
        link = re.search(r'href="([^"]*reset-credentials[^"]*)"', self._page)
        assert link, "sayfada parola sıfırlama bağlantısı yok"
        self.open(html.unescape(link[1]))

    def submit(self, **fields: str) -> None:
        action = re.search(r'<form[^>]*action="([^"]+)"', self._page)
        assert action, "sayfada form yok"
        self._follow("POST", html.unescape(action[1]), {**self._hidden_fields(), **fields})

    def asks_for(self, field: str) -> bool:
        """Açık sayfada bu alan soruluyor mu? password, otp, totp (telefon tanıtma) gibi."""
        return self.returned_to is None and re.search(rf'name="{field}"', self._page) is not None

    @property
    def phone_secret(self) -> str:
        """Telefon tanıtma sayfasındaki karenin içindeki anahtar."""
        return self._hidden_fields()["totpSecret"]

    def tokens(self) -> dict[str, Any]:
        assert self.returned_to, "giriş tamamlanmadı"
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.returned_to).query))
        return self._token_request(
            grant_type="authorization_code",
            code=query["code"],
            redirect_uri=CALLBACKS[self._client_id],
            code_verifier=self._verifier,
        )

    def refresh(self, refresh_token: str) -> dict[str, Any]:
        return self._token_request(grant_type="refresh_token", refresh_token=refresh_token)

    def _token_request(self, **fields: str) -> dict[str, Any]:
        response = self._http.post(
            f"{self._base_url}/realms/codit/protocol/openid-connect/token",
            data={"client_id": self._client_id, "client_secret": CLIENT_SECRET, **fields},
        )
        response.raise_for_status()
        return dict(response.json())

    def _hidden_fields(self) -> dict[str, str]:
        fields: dict[str, str] = {}
        for tag in re.findall(r"<input[^>]*>", self._page):
            name, value = re.search(r'name="([^"]+)"', tag), re.search(r'value="([^"]*)"', tag)
            if name and 'type="hidden"' in tag:
                fields[name[1]] = html.unescape(value[1]) if value else ""
        return fields

    def _follow(self, method: str, url: str, form: dict[str, str] | None = None) -> None:
        url = urllib.parse.urljoin(self._base_url, url)
        response = self._send(method, url, form)
        while response.is_redirect:
            url = urllib.parse.urljoin(url, response.headers["location"])
            if url.startswith(tuple(CALLBACKS.values())):
                self.returned_to = url
                return
            response = self._send("GET", url)
        self.returned_to, self._page = None, response.text

    def _send(self, method: str, url: str, form: dict[str, str] | None = None) -> httpx2.Response:
        self._http.cookies.clear()
        cookies = "; ".join(f"{name}={value}" for name, value in self._cookies.items())
        response = self._http.request(method, url, data=form, headers={"Cookie": cookies})
        for line in response.headers.get_list("set-cookie"):
            name, _, value = line.split(";")[0].partition("=")
            if value and "max-age=0" not in line.lower():
                self._cookies[name] = value
            else:
                self._cookies.pop(name, None)
        return response
