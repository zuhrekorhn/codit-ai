"""Dinlenen anahtarların Redis'teki kaydı (ports/key_choice.py).

Her anahtarın sıralı bir kümesi vardır. Üyeleri modellerin adları, puanları dinlenmenin biteceği
andır. Bütün modellerde dinlenen anahtarın üyesi "*" olur.
"""

import logging
import time
import uuid
from collections.abc import Collection

from codit_platform.redis_client import create_redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

# Her cevaptan önce okunur, Redis yavaşlarsa cevap en çok bu kadar bekler.
TIMEOUT_SECONDS = 0.5
# En uzun dinlenmeden uzundur (domain/key_choice.py).
RECORD_TTL_SECONDS = 60 * 60
_ALL_MODELS = "*"


class RedisKeyRests:
    def __init__(self, url: str) -> None:
        self._redis = create_redis(url, timeout_seconds=TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        await self._redis.aclose()

    async def resting(self, key_ids: Collection[uuid.UUID], model: str) -> Collection[uuid.UUID]:
        return await self._with_any(key_ids, {_ALL_MODELS.encode(), model.encode()})

    async def refused(self, key_ids: Collection[uuid.UUID]) -> Collection[uuid.UUID]:
        return await self._with_any(key_ids, {_ALL_MODELS.encode()})

    async def _with_any(
        self, key_ids: Collection[uuid.UUID], stops: set[bytes]
    ) -> Collection[uuid.UUID]:
        ids, now = list(key_ids), time.time()
        try:
            async with self._redis.pipeline(transaction=False) as pipe:
                for key_id in ids:
                    pipe.zrangebyscore(_name(key_id), now, "+inf")
                found = await pipe.execute()
        except RedisError as error:
            _unavailable(error)
            return ()
        return [key_id for key_id, members in zip(ids, found, strict=True) if stops & {*members}]

    async def rest(self, key_id: uuid.UUID, model: str | None, seconds: int) -> None:
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.zadd(_name(key_id), {model or _ALL_MODELS: time.time() + seconds})
                pipe.expire(_name(key_id), RECORD_TTL_SECONDS)
                await pipe.execute()
        except RedisError as error:
            _unavailable(error)

    async def wake(self, key_id: uuid.UUID) -> None:
        try:
            await self._redis.delete(_name(key_id))
        except RedisError as error:
            _unavailable(error)


def _name(key_id: uuid.UUID) -> str:
    return f"model:key-rests:{key_id}"


def _unavailable(error: RedisError) -> None:
    logger.warning("key_rests.unavailable", extra={"error": type(error).__name__})
