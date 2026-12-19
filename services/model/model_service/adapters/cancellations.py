"""Durdurma işaretlerinin Redis'teki hali (ports/cancellations.py arayüzünün gerçek hali)."""

import uuid

from codit_platform.redis_client import create_redis
from redis.exceptions import RedisError

from model_service.ports.cancellations import CancellationsUnavailableError

# Cevap en fazla 5 dakika sürer, işaret ondan çok daha uzun yaşar (contracts/openapi/model.yaml).
CANCELLATION_TTL_SECONDS = 60 * 60
TIMEOUT_SECONDS = 2.0


class RedisCancellations:
    def __init__(self, url: str) -> None:
        # Burada tekrar denenmez. İşareti koyan chat kendisi tekrar dener, işarete bakan
        # süreç de yarım saniye sonra yeniden bakar.
        self._redis = create_redis(url, timeout_seconds=TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        await self._redis.aclose()

    async def request(self, message_id: uuid.UUID) -> None:
        try:
            await self._redis.set(_key(message_id), b"1", ex=CANCELLATION_TTL_SECONDS)
        except RedisError as error:
            raise CancellationsUnavailableError(type(error).__name__) from error

    async def requested(self, message_id: uuid.UUID) -> bool:
        try:
            return bool(await self._redis.exists(_key(message_id)))
        except RedisError as error:
            raise CancellationsUnavailableError(type(error).__name__) from error


def _key(message_id: uuid.UUID) -> str:
    return f"model:cancel:{message_id}"
