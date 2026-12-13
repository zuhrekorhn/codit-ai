"""Durdurma işaretlerinin Redis'teki hali (ports/cancellations.py arayüzünün gerçek hali)."""

import uuid

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from model_service.ports.cancellations import CancellationsUnavailableError

# Cevap en fazla 5 dakika sürer, işaret ondan çok daha uzun yaşar (contracts/openapi/model.yaml).
CANCELLATION_TTL_SECONDS = 60 * 60
TIMEOUT_SECONDS = 2.0


class RedisCancellations:
    def __init__(self, url: str) -> None:
        self._redis = Redis.from_url(
            url,
            socket_connect_timeout=TIMEOUT_SECONDS,
            socket_timeout=TIMEOUT_SECONDS,
            # Burada tekrar denenmez. İşareti koyan chat kendisi tekrar dener, işarete bakan
            # süreç de yarım saniye sonra yeniden bakar.
            retry=Retry(NoBackoff(), 0),
        )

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
