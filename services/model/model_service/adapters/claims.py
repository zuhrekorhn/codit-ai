"""Cevabı üretilen mesajların Redis'teki kaydı (ports/claims.py arayüzünün gerçek hali)."""

import uuid

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from model_service.ports.claims import ClaimsUnavailableError

# chat aynı mesaj için bu süreden sonra cevap istemez (contracts/openapi/model.yaml).
CLAIM_TTL_SECONDS = 24 * 60 * 60
TIMEOUT_SECONDS = 2.0


class RedisClaims:
    def __init__(self, url: str) -> None:
        self._redis = Redis.from_url(
            url,
            socket_connect_timeout=TIMEOUT_SECONDS,
            socket_timeout=TIMEOUT_SECONDS,
            # Tekrar deneme bilerek kapalı. İlk istek mesajı ayırıp cevabı yolda kaybolursa
            # ikincisi "zaten var" derdi ve hiç cevaplanmamış mesaj tekrar sanılırdı.
            retry=Retry(NoBackoff(), 0),
        )

    async def aclose(self) -> None:
        await self._redis.aclose()

    async def claim(self, message_id: uuid.UUID) -> bool:
        try:
            # NX: anahtar yoksa yazar. Bakmak ve yazmak Redis'te tek adımdır.
            created = await self._redis.set(
                f"model:completion:{message_id}", b"1", nx=True, ex=CLAIM_TTL_SECONDS
            )
        except RedisError as error:
            raise ClaimsUnavailableError(type(error).__name__) from error
        return bool(created)
