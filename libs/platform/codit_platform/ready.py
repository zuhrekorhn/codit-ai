"""Her servisin açtığı GET /ready ucu: servis veritabanına ve Redis'e ulaşabiliyor mu?

/health yalnızca sürecin ayakta olduğunu söyler. Bu uç başka servislere bakmaz, yoksa tek bir
servisin kapanması hepsini hazır değil gösterirdi. Traefik onu dışarıya açmaz
(contracts/openapi/README.md).
"""

import asyncio
import logging
from collections.abc import Awaitable

from fastapi import APIRouter
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from codit_platform.health import HealthResponse
from codit_platform.problems import ProblemError

logger = logging.getLogger(__name__)

# Cevap vermeyen bir veritabanı ucu asılı bırakmasın.
TIMEOUT_SECONDS = 3.0


def ready_router(engine: AsyncEngine, *, redis_url: str | None = None) -> APIRouter:
    """redis_url yalnızca Redis kullanan serviste verilir."""
    router = APIRouter()

    @router.get("/ready", include_in_schema=False)
    async def ready() -> HealthResponse:
        checks = [_is_reachable("database", _ask_database(engine))]
        if redis_url is not None:
            checks.append(_is_reachable("redis", _ask_redis(redis_url)))
        if not all(await asyncio.gather(*checks)):
            raise ProblemError(503, "service_unavailable")
        return HealthResponse()

    return router


async def _is_reachable(dependency: str, question: Awaitable[None]) -> bool:
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            await question
    except Exception as error:
        # Hatanın metninde sunucunun adresi olabilir, bu yüzden yalnızca türü yazılır.
        logger.warning(
            "ready.dependency_unavailable",
            extra={"dependency": dependency, "error_type": type(error).__name__},
        )
        return False
    return True


async def _ask_database(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def _ask_redis(url: str) -> None:
    # Her soruda yeni bağlantı açılır. Uç seyrek çağrılır, açık tutulan bir bağlantıya gerek yok.
    async with Redis.from_url(url, retry=Retry(NoBackoff(), 0)) as redis:
        await redis.ping()
