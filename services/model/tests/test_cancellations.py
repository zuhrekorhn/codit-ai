"""Durdurma işaretleri, gerçek Redis ile."""

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
from redis.asyncio import Redis

from model_service.adapters.cancellations import RedisCancellations
from model_service.ports.cancellations import CancellationsUnavailableError

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def cancellations(redis_url: str) -> AsyncIterator[RedisCancellations]:
    cancellations = RedisCancellations(redis_url)
    yield cancellations
    await cancellations.aclose()


async def test_isareti_servisin_baska_bir_kopyasi_gorur(
    cancellations: RedisCancellations, redis_url: str
) -> None:
    message_id, other_copy = uuid.uuid4(), RedisCancellations(redis_url)
    assert await other_copy.requested(message_id) is False

    await cancellations.request(message_id)

    assert await other_copy.requested(message_id) is True
    assert await other_copy.requested(uuid.uuid4()) is False
    await other_copy.aclose()


async def test_isaret_bir_saat_sonra_silinir(
    cancellations: RedisCancellations, redis_url: str
) -> None:
    message_id = uuid.uuid4()
    await cancellations.request(message_id)

    async with Redis.from_url(redis_url) as redis:
        (key,) = [key async for key in redis.scan_iter(match=f"*{message_id}*")]
        assert 3_590 <= await redis.ttl(key) <= 3_600


# Havuz 50 bağlantı açar, kalan istekleri sıraya alır. Takım büyükken bu sırada başlayan tam bir
# çöp toplama turu olay döngüsünü 2 saniyeden uzun durdurup cevap süresini dolduruyordu.
@pytest.mark.usefixtures("no_gc_pause")
async def test_cok_sayida_cevap_ayni_anda_bakabilir(cancellations: RedisCancellations) -> None:
    message_id = uuid.uuid4()
    await cancellations.request(message_id)

    answers = await asyncio.gather(*(cancellations.requested(message_id) for _ in range(500)))

    assert answers == [True] * 500


async def test_redise_ulasilamazsa_hata_verilir() -> None:
    cancellations = RedisCancellations("redis://:gizli@127.0.0.1:1")

    for call in (cancellations.request, cancellations.requested):
        with pytest.raises(CancellationsUnavailableError) as error:
            await call(uuid.uuid4())
        assert "gizli" not in str(error.value)

    await cancellations.aclose()
