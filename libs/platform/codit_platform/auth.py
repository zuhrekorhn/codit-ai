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

from codit_platform.http_client import ServiceClient
from codit_platform.problems import ProblemError
from codit_platform.signing_keys import InvalidTokenError, SigningKeys

logger = logging.getLogger(__name__)

AUDIENCE = "codit-api"
# Keycloak'ın imza algoritması. Token'ın başlığında yazana güvenilmez, yalnızca bu kabul edilir.
ALGORITHM = "RS256"
KEYS_PATH = "/realms/codit/protocol/openid-connect/certs"
# Sunucuların saatleri arasında hoş görülen fark.
LEEWAY_SECONDS = 10
# Paroladan sonra telefon kodunun da girildiğini söyleyen kademe (realm dosyasında acr.loa.map).
SECOND_FACTOR = "mfa"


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
    # Girişin kademesi. Yalnızca yönetici uçları bakar.
    acr: str | None = None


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
    roles: frozenset[str] = frozenset()


@dataclass(frozen=True)
class User:
    """Profili olan kullanıcı. Kimlikler bizim kimliklerimizdir (account verir)."""

    user_id: uuid.UUID
    workspace_ids: frozenset[uuid.UUID]
    roles: frozenset[str]
    # Verdiği zorunlu onaylar, metnin sürümüyle: terms:v1 (ADR 0013).
    consents: frozenset[str] = frozenset()
    # Paroladan sonra telefon kodunu da girdi mi?
    second_factor: bool = False


class TokenVerifier:
    """Token'ın imzasını, süresini, yayınlayanını ve hedefini doğrular."""

    def __init__(
        self,
        keycloak: ServiceClient,
        *,
        issuer: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._keys = SigningKeys(keycloak, KEYS_PATH, ALGORITHM, clock=clock)
        self._issuer = issuer

    async def verify(self, token: str) -> dict[str, Any]:
        """Geçerli token'ın içindeki bilgileri döner, değilse InvalidTokenError fırlatır."""
        try:
            key = await self._keys.key(jwt.get_unverified_header(token).get("kid"))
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
        frozenset(claims.roles),
    )


async def current_user(claims: Annotated[_UserClaims, Depends(_user_claims)]) -> User:
    """Giriş yapmış kullanıcı. Profili yoksa 401 profile_required döner."""
    if claims.uid is None or not claims.wids:
        raise _unauthenticated("profile_required")
    return User(
        claims.uid,
        frozenset(claims.wids),
        frozenset(claims.roles),
        frozenset(claims.consents),
        claims.acr == SECOND_FACTOR,
    )


async def current_admin(user: Annotated[User, Depends(current_user)]) -> User:
    """/v1/admin/ uçları içindir: admin rolü olmayan kullanıcı 403 alır.

    Telefon kodunu girmeden giriş yapmış yönetici 401 alır, panel onu yeniden girişe yollar.
    """
    if "admin" not in user.roles:
        raise ProblemError(403, "forbidden")
    if not user.second_factor:
        logger.info("auth.second_factor_missing")
        raise _unauthenticated("second_factor_required")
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
