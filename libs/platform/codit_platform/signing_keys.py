"""Token'ların imzasını doğrulayan açık anahtarlar. Onları yayınlayan servisten alınır.

Anahtarlar bellekte tutulur, bu yüzden istek başına ağ çağrısı yapılmaz ve yayınlayan servis
kısa süre çökse de token'lar doğrulanır. Kullanıcı token'ının anahtarlarını Keycloak, misafir
token'ınınkini account yayınlar.
"""

import asyncio
import logging
import time
from collections.abc import Callable

import jwt

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError

logger = logging.getLogger(__name__)

# Anahtarlar saatte bir yenilenir. Yayından kaldırılan anahtar en geç o zaman geçersiz olur.
KEYS_MAX_AGE_SECONDS = 3600.0
# Tanınmayan anahtar kimliği gelince anahtarlar yeniden sorulur, ama en sık bu aralıkla.
# Yoksa uydurma kimlikli token'lar gönderen biri her istekte karşı servisi yorardı.
KEYS_MIN_INTERVAL_SECONDS = 30.0


class InvalidTokenError(Exception):
    """Token kabul edilmedi. reason log içindir, istemciye söylenmez."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class SigningKeys:
    """path'teki anahtar listesi (JWKS). Yalnızca verilen algoritmanın anahtarları kullanılır."""

    def __init__(
        self,
        publisher: ServiceClient,
        path: str,
        algorithm: str,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._publisher = publisher
        self._path = path
        self._algorithm = algorithm
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] | None = None
        self._fetched_at = 0.0
        self._tried_at = 0.0
        self._failures = 0
        # Anahtarlar aynı anda birçok istek için gerekliyse tek istek gitsin.
        self._lock = asyncio.Lock()

    async def key(self, kid: str | None) -> jwt.PyJWK:
        # Anahtar biliniyorsa ve yenileme zaten sürüyorsa beklenmez. Karşı servis yavaşken bile
        # istekler eldeki anahtarla devam eder.
        known = self._keys is not None and kid in self._keys
        if self._needs_refresh(kid) and not (known and self._lock.locked()):
            failures = self._failures
            async with self._lock:
                # Beklerken başka bir istek anahtarları alamadıysa sonucu paylaşılır. Herkes
                # sırayla kendisi denese son istek dakikalarca bekleyebilirdi.
                if self._keys is None and self._failures != failures:
                    raise ServiceUnavailableError(self._publisher.service)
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
        try:
            response = await self._publisher.get(self._path, retry=self._keys is None)
        except ServiceTokenError as error:
            # Kendi servis token'ımız alınamadı. Eldeki anahtarlar yine de kullanılabilir.
            logger.error("auth.keys_refused", extra={"reason": "service_token"})
            raise ServiceUnavailableError(self._publisher.service) from error
        if response.status_code != 200:
            logger.error("auth.keys_refused", extra={"status": response.status_code})
            raise ServiceUnavailableError(self._publisher.service)
        # Keycloak aynı listede şifreleme anahtarlarını da yayınlar (use: enc).
        return {
            item["kid"]: jwt.PyJWK(item)
            for item in response.json()["keys"]
            if item.get("use") == "sig" and item.get("alg") == self._algorithm
        }
