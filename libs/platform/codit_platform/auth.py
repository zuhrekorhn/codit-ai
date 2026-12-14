"""Token doğrulama: her servis gelen token'ı kendisi doğrular (ADR 0004).

Kurallar contracts/openapi/README.md'de, 2. bölüm (kullanıcı) ve 5. bölüm (servis).
İmza Keycloak'ın açık anahtarlarıyla kontrol edilir. Anahtarlar bellekte tutulur, bu yüzden
istek başına ağ çağrısı yapılmaz ve Keycloak kısa süre çökse de token'lar doğrulanır.

Kullanım (servisin main.py dosyasında bir kez):

    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))

Sonra api/ katmanında uç hangi token'ı istiyorsa onun bağımlılığını yazar:

    user: Annotated[User, Depends(current_user)]
    caller: Annotated[str, Depends(calling_service("chat", "media-jobs"))]

Log'a token ve içindeki bilgiler yazılmaz, yalnızca reddedilme nedeni yazılır.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

import jwt
from fastapi import Depends, FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ValidationError

from codit_platform.http_client import ServiceClient, ServiceUnavailableError
from codit_platform.problems import ProblemError

logger = logging.getLogger(__name__)

AUDIENCE = "codit-api"
# Keycloak'ın imza algoritması. Token'ın başlığında yazana güvenilmez, yalnızca bu kabul edilir.
ALGORITHM = "RS256"
KEYS_PATH = "/realms/codit/protocol/openid-connect/certs"
# Sunucuların saatleri arasında hoş görülen fark.
LEEWAY_SECONDS = 10
# Anahtarlar saatte bir yenilenir. Keycloak'tan kaldırılan anahtar en geç o zaman geçersiz olur.
KEYS_MAX_AGE_SECONDS = 3600.0
# Tanınmayan anahtar kimliği gelince anahtarlar yeniden sorulur, ama en sık bu aralıkla.
# Yoksa uydurma kimlikli token'lar gönderen biri her istekte Keycloak'ı yorardı.
KEYS_MIN_INTERVAL_SECONDS = 30.0


class InvalidTokenError(Exception):
    """Token kabul edilmedi. reason log içindir, istemciye söylenmez."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _UserClaims(BaseModel):
    sub: str
    # Keycloak servis token'ına roles yazmaz (infra/keycloak/realm). Kullanıcı token'ı bununla
    # ayırt edilir, çünkü imza, iss ve aud ikisinde de aynıdır.
    roles: list[str]
    name: str | None = None
    uid: uuid.UUID | None = None
    wids: list[uuid.UUID] = []
    consents: list[str] = []
    # Parolanın en son girildiği an, saniye olarak. Token yenilenince değişmez.
    auth_time: int | None = None


@dataclass(frozen=True)
class Identity:
    """Keycloak'ta giriş yapmış, ama bizde henüz profili olmayabilecek kişi."""

    subject: str
    name: str | None
    # Token'a daha önce yazılmış kimlikler. İlk girişte boştur.
    user_id: uuid.UUID | None = None
    workspace_ids: frozenset[uuid.UUID] = frozenset()
    consents: frozenset[str] = frozenset()
    # Parolasını en son ne zaman girdi? Keycloak bunu yalnızca tarayıcıdan girişte yazar.
    authenticated_at: datetime | None = None


@dataclass(frozen=True)
class User:
    """Profili olan kullanıcı. Kimlikler bizim kimliklerimizdir (account verir)."""

    user_id: uuid.UUID
    workspace_ids: frozenset[uuid.UUID]
    roles: frozenset[str]
    # Verdiği zorunlu onaylar, metnin sürümüyle: terms:v1 (ADR 0013).
    consents: frozenset[str] = frozenset()


class TokenVerifier:
    """Token'ın imzasını, süresini, yayınlayanını ve hedefini doğrular."""

    def __init__(
        self,
        keycloak: ServiceClient,
        *,
        issuer: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._keycloak = keycloak
        self._issuer = issuer
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] | None = None
        self._fetched_at = 0.0
        self._tried_at = 0.0
        self._failures = 0
        # Anahtarlar aynı anda birçok istek için gerekliyse Keycloak'a tek istek gitsin.
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> dict[str, Any]:
        """Geçerli token'ın içindeki bilgileri döner, değilse InvalidTokenError fırlatır."""
        try:
            key = await self._key(jwt.get_unverified_header(token).get("kid"))
            claims = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=self._issuer,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as error:
            raise InvalidTokenError(type(error).__name__) from None
        # Keycloak kimlik token'ını (ID token) da aynı anahtarla imzalar.
        if claims.get("typ") != "Bearer":
            raise InvalidTokenError("not_an_access_token")
        return claims

    async def _key(self, kid: str | None) -> jwt.PyJWK:
        # Anahtar biliniyorsa ve yenileme zaten sürüyorsa beklenmez. Keycloak yavaşken bile
        # istekler eldeki anahtarla devam eder.
        known = self._keys is not None and kid in self._keys
        if self._needs_refresh(kid) and not (known and self._lock.locked()):
            failures = self._failures
            async with self._lock:
                # Beklerken başka bir istek Keycloak'a ulaşamadıysa sonucu paylaşılır. Herkes
                # sırayla kendisi denese son istek dakikalarca bekleyebilirdi.
                if self._keys is None and self._failures != failures:
                    raise ServiceUnavailableError(self._keycloak.service)
                if self._needs_refresh(kid):
                    await self._refresh()
        key = (self._keys or {}).get(kid or "")
        if key is None:
            raise InvalidTokenError("unknown_key")
        return key

    def _needs_refresh(self, kid: str | None) -> bool:
        if self._keys is None:
            return True
        now = self._clock()
        expired = now - self._fetched_at >= KEYS_MAX_AGE_SECONDS
        may_ask = now - self._tried_at >= KEYS_MIN_INTERVAL_SECONDS
        return may_ask and (expired or kid not in self._keys)

    async def _refresh(self) -> None:
        self._tried_at = self._clock()
        try:
            keys = await self._fetch()
        except ServiceUnavailableError:
            self._failures += 1
            if self._keys is None:
                raise
            logger.warning("auth.keys_not_refreshed")
            return
        self._keys = keys
        self._fetched_at = self._tried_at

    async def _fetch(self) -> dict[str, jwt.PyJWK]:
        # Eldeki anahtarlar varken tekrar denenmez, istek boşuna bekletilmez.
        response = await self._keycloak.get(KEYS_PATH, retry=self._keys is None)
        if response.status_code != 200:
            logger.error("auth.keys_refused", extra={"status": response.status_code})
            raise ServiceUnavailableError(self._keycloak.service)
        # Keycloak aynı listede şifreleme anahtarlarını da yayınlar (use: enc).
        return {
            item["kid"]: jwt.PyJWK(item)
            for item in response.json()["keys"]
            if item.get("use") == "sig" and item.get("alg") == ALGORITHM
        }


def add_auth(app: FastAPI, verifier: TokenVerifier) -> None:
    """Doğrulayıcıyı uygulamaya bağlar. Aşağıdaki bağımlılıklar onu buradan alır."""
    app.state.token_verifier = verifier


def _unauthenticated(code: str = "unauthenticated") -> ProblemError:
    return ProblemError(401, code, headers={"WWW-Authenticate": "Bearer"})


def _rejected(reason: str) -> ProblemError:
    logger.info("auth.token_rejected", extra={"reason": reason})
    return _unauthenticated()


async def _claims(
    request: Request, credentials: HTTPAuthorizationCredentials | None
) -> dict[str, Any]:
    if credentials is None:
        raise _unauthenticated()
    verifier: TokenVerifier = request.app.state.token_verifier
    try:
        return await verifier.verify(credentials.credentials)
    except InvalidTokenError as error:
        raise _rejected(error.reason) from None


# Adlar sözleşmedeki adlarla aynı (contracts/openapi/common.yaml, securitySchemes).
_user_bearer = HTTPBearer(scheme_name="userBearer", bearerFormat="JWT", auto_error=False)
_service_bearer = HTTPBearer(scheme_name="serviceBearer", bearerFormat="JWT", auto_error=False)


async def _user_claims(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_user_bearer)],
) -> _UserClaims:
    claims = await _claims(request, credentials)
    if "roles" not in claims:
        raise _rejected("not_a_user_token")
    try:
        return _UserClaims.model_validate(claims)
    except ValidationError:
        # Pydantic'in hata metni token'daki değerleri taşır, log'a yazılmaz.
        raise _rejected("malformed_claims") from None


async def current_identity(claims: Annotated[_UserClaims, Depends(_user_claims)]) -> Identity:
    """Yalnızca account'un POST /v1/me ucu içindir: uid'si olmayan token'ı da kabul eder."""
    signed_in = claims.auth_time
    return Identity(
        claims.sub,
        claims.name,
        claims.uid,
        frozenset(claims.wids),
        frozenset(claims.consents),
        None if signed_in is None else datetime.fromtimestamp(signed_in, UTC),
    )


async def current_user(claims: Annotated[_UserClaims, Depends(_user_claims)]) -> User:
    """Giriş yapmış kullanıcı. Profili yoksa 401 profile_required döner."""
    if claims.uid is None or not claims.wids:
        raise _unauthenticated("profile_required")
    return User(
        claims.uid, frozenset(claims.wids), frozenset(claims.roles), frozenset(claims.consents)
    )


async def current_admin(user: Annotated[User, Depends(current_user)]) -> User:
    """/v1/admin/ uçları içindir: admin rolü olmayan kullanıcı 403 alır."""
    if "admin" not in user.roles:
        raise ProblemError(403, "forbidden")
    return user


def calling_service(*allowed: str) -> Callable[..., Awaitable[str]]:
    """/internal/ uçları içindir: yalnızca adı verilen servisleri kabul eder, adını döner."""

    async def dependency(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_service_bearer)],
    ) -> str:
        claims = await _claims(request, credentials)
        caller = claims.get("azp")
        if "roles" in claims or caller not in allowed:
            raise ProblemError(403, "forbidden")
        return str(caller)

    return dependency
