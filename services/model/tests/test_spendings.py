"""Cevapların harcama kaydı, gerçek Redis ile."""

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
from redis.asyncio import Redis

from model_service.adapters.spendings import RedisSpendings
from model_service.domain.spending import CompletionSpending
from model_service.ports.spendings import SpendingsUnavailableError

pytestmark = pytest.mark.anyio
SPENDING = CompletionSpending(
    state="running",
    model_id=uuid.uuid4(),
    fallback_from_model_id=None,
    input_tokens=None,
    output_tokens=None,
    input_per_mtok=None,
    output_per_mtok=None,
    cost=0,
    platform_cost=60_000,
    cost_notes=("hidden_thinking", "cost_unknown"),
    usage_estimated=False,
    latency_ms=12,
    system_prompt_version="v1",
    reasoning_effort="low",
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def spendings(redis_url: str) -> AsyncIterator[RedisSpendings]:
    spendings = RedisSpendings(redis_url)
    yield spendings
    await spendings.aclose()


async def test_son_yazilan_harcama_okunur(spendings: RedisSpendings) -> None:
    message_id = uuid.uuid4()
    assert await spendings.load(message_id) is None

    await spendings.save(message_id, SPENDING)
    assert await spendings.load(message_id) == SPENDING


async def test_kayit_bir_gun_sonra_silinir(spendings: RedisSpendings, redis_url: str) -> None:
    message_id = uuid.uuid4()
    await spendings.save(message_id, SPENDING)

    async with Redis.from_url(redis_url) as redis:
        assert 86_390 <= await redis.ttl(f"model:spending:{message_id}") <= 86_400


async def test_okunamayan_kayit_yok_sayilir(spendings: RedisSpendings, redis_url: str) -> None:
    # Servisin başka bir sürümü farklı biçimde yazmış olabilir.
    message_id = uuid.uuid4()
    async with Redis.from_url(redis_url) as redis:
        await redis.set(f"model:spending:{message_id}", b'{"state":"baska"}')

    assert await spendings.load(message_id) is None


async def test_cok_sayida_cevabin_harcamasi_ayni_anda_yazilir(spendings: RedisSpendings) -> None:
    message_ids = [uuid.uuid4() for _ in range(500)]

    await asyncio.gather(*(spendings.save(message_id, SPENDING) for message_id in message_ids))

    saved = await asyncio.gather(*(spendings.load(message_id) for message_id in message_ids))
    assert saved == [SPENDING] * 500


async def test_redise_ulasilamazsa_hata_verilir() -> None:
    spendings = RedisSpendings("redis://:gizli@127.0.0.1:1")

    with pytest.raises(SpendingsUnavailableError) as error:
        await spendings.save(uuid.uuid4(), SPENDING)
    with pytest.raises(SpendingsUnavailableError):
        await spendings.load(uuid.uuid4())

    assert "gizli" not in str(error.value)
    await spendings.aclose()
