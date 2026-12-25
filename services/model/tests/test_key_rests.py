"""Dinlenen anahtarların kaydı, gerçek Redis ile."""

import uuid
from collections.abc import AsyncIterator

import pytest

from model_service.adapters.key_rests import RedisKeyRests

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def rests(redis_url: str) -> AsyncIterator[RedisKeyRests]:
    rests = RedisKeyRests(redis_url)
    yield rests
    await rests.aclose()


async def test_anahtar_butun_modellerde_ya_da_tek_modelde_dinlenir(rests: RedisKeyRests) -> None:
    dead, partial, healthy = (uuid.uuid4() for _ in range(3))
    await rests.rest(dead, None, 60)
    await rests.rest(partial, "gpt-7", 60)

    assert set(await rests.resting([dead, partial, healthy], "gpt-7")) == {dead, partial}
    assert set(await rests.resting([dead, partial, healthy], "gpt-8")) == {dead}
    assert list(await rests.refused([dead, partial, healthy])) == [dead]


async def test_dinlenme_suresi_dolunca_ya_da_uyandirilinca_biter(rests: RedisKeyRests) -> None:
    expired, renewed = uuid.uuid4(), uuid.uuid4()
    await rests.rest(expired, None, -1)
    await rests.rest(renewed, None, 60)
    await rests.rest(renewed, "gpt-7", 60)
    await rests.wake(renewed)

    assert list(await rests.resting([expired, renewed], "gpt-7")) == []


async def test_redise_ulasilamazsa_anahtarlar_saglam_sayilir(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rests = RedisKeyRests("redis://127.0.0.1:1/0")
    key = uuid.uuid4()

    await rests.rest(key, None, 60)
    await rests.wake(key)
    assert list(await rests.resting([key], "gpt-7")) == []
    assert caplog.messages == ["key_rests.unavailable"] * 3
    await rests.aclose()
