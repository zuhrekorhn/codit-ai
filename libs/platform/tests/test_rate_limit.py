"""Hız sınırının sayacı, gerçek Redis ile."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator

import pytest
from codit_platform.http_client import ServiceUnavailableError
from codit_platform.rate_limit import RedisRateLimiter
from redis.asyncio import Redis

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def key() -> str:
    """Her testin kendi sayacı."""
    return f"test:hiz:{uuid.uuid4()}"


@pytest.fixture
async def limiter(redis_url: str) -> AsyncIterator[RedisRateLimiter]:
    """Dakikada iki isteğe izin verir."""
    limiter = RedisRateLimiter(redis_url, limit=2, window_seconds=60)
    yield limiter
    await limiter.aclose()


async def test_sinira_kadar_izin_verir_sonra_bekletir(limiter: RedisRateLimiter, key: str) -> None:
    waits = [await limiter.hit(key) for _ in range(3)]

    assert waits[:2] == [0, 0]
    assert 55 <= waits[2] <= 60


async def test_sayaclar_birbirinden_bagimsiz(limiter: RedisRateLimiter, key: str) -> None:
    for _ in range(3):
        await limiter.hit(key)

    assert await limiter.hit(f"{key}:baska") == 0


async def test_servisin_kopyalari_ayni_sayaci_gorur(redis_url: str, key: str) -> None:
    # Her istek servisin ayrı bir kopyasına düşmüş gibi kendi bağlantısını kullanır.
    copies = [RedisRateLimiter(redis_url, limit=3, window_seconds=60) for _ in range(10)]

    waits = await asyncio.gather(*(copy.hit(key) for copy in copies))

    assert waits.count(0) == 3
    for copy in copies:
        await copy.aclose()


async def test_sure_dolunca_yeniden_izin_verir(redis_url: str, key: str) -> None:
    limiter = RedisRateLimiter(redis_url, limit=1, window_seconds=1)
    assert await limiter.hit(key) == 0
    assert await limiter.hit(key) == 1

    await asyncio.sleep(1.1)

    assert await limiter.hit(key) == 0
    await limiter.aclose()


async def test_geri_cevrilen_istek_sureyi_uzatmaz(
    limiter: RedisRateLimiter, key: str, redis_url: str
) -> None:
    await limiter.hit(key)
    async with Redis.from_url(redis_url) as redis:
        # Sayacın silinmesine 5 saniye kalmış.
        await redis.expire(key, 5)

        for _ in range(4):
            await limiter.hit(key)

        assert 0 < await redis.ttl(key) <= 5


async def test_cok_sayida_istek_ayni_anda_sayilir(redis_url: str, key: str) -> None:
    limiter = RedisRateLimiter(redis_url, limit=400, window_seconds=60)

    waits = await asyncio.gather(*(limiter.hit(key) for _ in range(500)))

    assert waits.count(0) == 400
    await limiter.aclose()


async def test_redise_ulasilamazsa_hata_verir(caplog: pytest.LogCaptureFixture) -> None:
    limiter = RedisRateLimiter("redis://:gizli@127.0.0.1:1", limit=2, window_seconds=60)

    with caplog.at_level(logging.WARNING), pytest.raises(ServiceUnavailableError) as error:
        await limiter.hit("test:hiz:kullanici-1")

    assert error.value.service == "redis"
    assert [record.message for record in caplog.records] == ["rate_limit.unavailable"]
    # Sayacın adında kullanıcının kimliği var, parola da adreste. İkisi de log'a yazılmaz.
    written = str([record.__dict__ for record in caplog.records])
    assert "gizli" not in written
    assert "kullanici-1" not in written
    await limiter.aclose()
