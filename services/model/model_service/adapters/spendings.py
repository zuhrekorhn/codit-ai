"""Cevapların harcama kaydının Redis'teki hali (ports/spendings.py arayüzünün gerçek hali)."""

import logging
import uuid

from codit_platform.redis_client import create_redis
from pydantic import TypeAdapter, ValidationError
from redis.exceptions import RedisError

from model_service.domain.spending import CompletionSpending
from model_service.ports.spendings import SpendingsUnavailableError

logger = logging.getLogger(__name__)

# chat harcamayı en geç bu süre içinde sorar (contracts/openapi/model.yaml).
SPENDING_TTL_SECONDS = 24 * 60 * 60
# Yazma cevabı bekletir. Redis yavaşlarsa kullanıcı sırada, bağlanırken ve cevapta en çok bu
# kadar bekler.
TIMEOUT_SECONDS = 1.0

_SPENDING = TypeAdapter(CompletionSpending)


class RedisSpendings:
    def __init__(self, url: str) -> None:
        self._redis = create_redis(url, timeout_seconds=TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        await self._redis.aclose()

    async def save(self, message_id: uuid.UUID, spending: CompletionSpending) -> None:
        try:
            await self._redis.set(
                _key(message_id), _SPENDING.dump_json(spending), ex=SPENDING_TTL_SECONDS
            )
        except RedisError as error:
            raise SpendingsUnavailableError(type(error).__name__) from error

    async def load(self, message_id: uuid.UUID) -> CompletionSpending | None:
        try:
            data = await self._redis.get(_key(message_id))
        except RedisError as error:
            raise SpendingsUnavailableError(type(error).__name__) from error
        if data is None:
            return None
        try:
            return _SPENDING.validate_json(data)
        except ValidationError:
            logger.error("spending.unreadable", extra={"message_id": str(message_id)})
            return None


def _key(message_id: uuid.UUID) -> str:
    return f"model:spending:{message_id}"
