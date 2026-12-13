"""Hız sınırı: bir sayacın belli bir sürede kaç kez artabileceği (ADR 0004).

Sayaç Redis'te durur, bu yüzden servisin bütün kopyaları aynı sayıyı görür. İlk istek sayacı
açar, süre dolunca Redis onu siler. Bir kullanıcı sürenin bitişine denk gelen kısa bir anda
sınırın iki katına kadar istek gönderebilir. Aşırı kullanımı durdurmak için bu kadarı yeterli.
"""

import logging
import math

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from codit_platform.http_client import ServiceUnavailableError

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 2.0


class RedisRateLimiter:
    def __init__(self, url: str, *, limit: int, window_seconds: int) -> None:
        self._limit = limit
        self._window_seconds = window_seconds
        self._redis = Redis.from_url(
            url,
            socket_connect_timeout=TIMEOUT_SECONDS,
            socket_timeout=TIMEOUT_SECONDS,
            # Tekrar deneme bilerek kapalı. Cevabı yolda kaybolan istek iki kez sayılırdı.
            retry=Retry(NoBackoff(), 0),
        )

    async def aclose(self) -> None:
        await self._redis.aclose()

    async def hit(self, key: str) -> int:
        """İsteği sayar. İzin varsa 0, sınır dolduysa kaç saniye bekleneceğini döner.

        Redis'e ulaşılamazsa ServiceUnavailableError verir. Geri çevrilen istek süreyi uzatmaz.
        """
        try:
            # Üç komut Redis'te tek adımda çalışır. Araya başka istek giremez ve süresiz
            # bir sayaç kalamaz.
            async with self._redis.pipeline(transaction=True) as commands:
                commands.set(key, 0, nx=True, ex=self._window_seconds)
                commands.incr(key)
                commands.pttl(key)
                _, count, left_ms = await commands.execute()
        except RedisError as error:
            # key kullanıcının kimliğini taşıyabilir, bu yüzden yazılmaz.
            logger.warning("rate_limit.unavailable", extra={"error_type": type(error).__name__})
            raise ServiceUnavailableError("redis") from error
        is_allowed: bool = count <= self._limit
        return 0 if is_allowed else max(1, math.ceil(left_ms / 1000))
