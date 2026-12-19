"""Yük denemesinde Keycloak'ın yerine geçer: anahtarı açılışta üretir ve token imzalar.

Parola sormadan herkese token verir. Bu yüzden yalnızca dışarıya port açmayan deneme
kurulumunda çalışır (infra/load-test/compose.yaml).

    GET  /realms/codit/protocol/openid-connect/certs  servislerin okuduğu açık anahtar
    POST /realms/codit/protocol/openid-connect/token  chat'in servis token'ı
    GET  /users?count=1000                            sahte kullanıcılar ve token'ları
"""

import json
import os
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "http://127.0.0.1:8080/realms/codit"
CONSENTS = os.environ.get("REQUIRED_CONSENTS", "terms:v1,privacy_notice:v1").split(",")
LIFETIME_SECONDS = 3600
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)


def sign(claims: dict[str, Any]) -> str:
    now = int(time.time())
    base = {"iss": ISSUER, "aud": "codit-api", "typ": "Bearer", "iat": now}
    body = base | {"exp": now + LIFETIME_SECONDS} | claims
    return jwt.encode(body, KEY, algorithm="RS256", headers={"kid": "load-test"})


def fake_user() -> dict[str, str]:
    workspace = str(uuid.uuid4())
    claims = {"sub": str(uuid.uuid4()), "uid": str(uuid.uuid4()), "wids": [workspace]}
    return {
        "workspace_id": workspace,
        "token": sign(claims | {"roles": ["user"], "consents": CONSENTS}),
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path == "/users":
            count = int(parse_qs(url.query)["count"][0])
            self._send([fake_user() for _ in range(count)])
        else:
            self._send({"keys": [PUBLIC_KEY | {"kid": "load-test", "use": "sig", "alg": "RS256"}]})

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers["Content-Length"]))
        token = sign({"sub": "chat", "azp": "chat"})
        self._send({"access_token": token, "expires_in": LIFETIME_SECONDS, "token_type": "Bearer"})

    def _send(self, body: Any) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()  # noqa: S104 (kapsayıcı içi)
