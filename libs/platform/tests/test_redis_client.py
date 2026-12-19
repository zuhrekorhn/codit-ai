"""Redis havuzunun sınırı, gerçek Redis ile."""

import asyncio
import time

import pytest
from codit_platform.redis_client import create_redis
from redis.exceptions import RedisError

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_havuz_doluysa_istek_sirasini_bekler(redis_url: str) -> None:
    async with create_redis(redis_url, timeout_seconds=2, max_connections=1) as redis:
        # client() havuzdaki tek bağlantıyı blok bitene kadar tutar.
        async with redis.client():
            waiting = asyncio.ensure_future(redis.exists("test:yok"))
            await asyncio.sleep(0.1)
            assert not waiting.done()

        assert await waiting == 0


async def test_bosalmayan_havuzda_bekleme_sinirlidir(redis_url: str) -> None:
    async with (
        create_redis(redis_url, timeout_seconds=0.3, max_connections=1) as redis,
        redis.client(),
    ):
        started = time.monotonic()

        with pytest.raises(RedisError):
            await redis.exists("test:yok")

        assert 0.2 < time.monotonic() - started < 1
