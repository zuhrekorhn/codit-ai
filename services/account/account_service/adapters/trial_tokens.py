"""Misafir token'ını imzalar ve açık anahtarlarını yayınlar (ES256 imzalı JWT).

Ayarın biçimi (TRIAL_SIGNING_KEYS) CHAT_MASTER_KEYS ile aynı: "kimlik=anahtar", birden fazlaysa
virgülle ayrılır. Anahtar, base64 yazılmış 32 bayttır. İlk anahtar yeni token'ları imzalar,
diğerleri yalnızca eski token'ları tanımak için durur. Anahtarı değiştirirken eskisi 7 gün daha
listede kalmalı, yoksa açık misafir sohbetleri okunamaz olur.
"""

import base64
import binascii
import json
import re
import uuid
from datetime import datetime
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from pydantic import SecretStr

ALGORITHM = "ES256"
ISSUER = "codit-account"
AUDIENCE = "codit-trial"
KEY_BYTES = 32
_KEY_ID = re.compile(r"[a-z0-9-]+")


class TrialKeyError(Exception):
    """Ayardaki anahtar kullanılamıyor. Hata metni anahtarın değerini taşımaz."""


class SignedTrialTokens:
    def __init__(self, setting: SecretStr) -> None:
        self._keys = _parse(setting.get_secret_value())
        self._current_id = next(iter(self._keys))

    def issue(self, session_id: uuid.UUID, issued_at: datetime, expires_at: datetime) -> str:
        claims = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": str(session_id),
            "iat": issued_at,
            "exp": expires_at,
        }
        key = self._keys[self._current_id]
        return jwt.encode(claims, key, ALGORITHM, headers={"kid": self._current_id})

    def read(self, token: str) -> uuid.UUID | None:
        try:
            key = self._keys[jwt.get_unverified_header(token).get("kid", "")]
            claims = jwt.decode(
                token,
                key.public_key(),
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=ISSUER,
                options={"require": ["exp", "sub"]},
            )
            return uuid.UUID(claims["sub"])
        except (KeyError, ValueError, jwt.PyJWTError):
            return None

    def public_keys(self) -> list[dict[str, Any]]:
        """JWKS'teki anahtarlar (RFC 7517). Gizli kısım yoktur."""
        return [
            json.loads(ECAlgorithm.to_jwk(key.public_key()))
            | {"kid": key_id, "use": "sig", "alg": ALGORITHM}
            for key_id, key in self._keys.items()
        ]


def _parse(value: str) -> dict[str, ec.EllipticCurvePrivateKey]:
    keys: dict[str, ec.EllipticCurvePrivateKey] = {}
    for position, item in enumerate(value.split(","), start=1):
        key_id, _, encoded = item.strip().partition("=")
        if not _KEY_ID.fullmatch(key_id) or key_id in keys:
            raise TrialKeyError(f"TRIAL_SIGNING_KEYS: {position}. anahtarın kimliği geçersiz")
        try:
            raw = base64.b64decode(encoded, validate=True)
            if len(raw) != KEY_BYTES:
                raise ValueError
            keys[key_id] = ec.derive_private_key(int.from_bytes(raw), ec.SECP256R1())
        except (binascii.Error, ValueError):
            raise TrialKeyError(
                f"TRIAL_SIGNING_KEYS: {position}. anahtar base64 32 bayt değil"
            ) from None
    return keys
