"""Cevabı üretilen mesajların kaydı, gerçek Redis ile."""

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
from redis.asyncio import Redis

from model_service.adapters.claims import RedisClaims
from model_service.ports.claims import ClaimsUnavailableError

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def claims(redis_url: str) -> AsyncIterator[RedisClaims]:
    claims = RedisClaims(redis_url)
    yield claims
    await claims.aclose()


async def test_mesaj_yalnizca_bir_kez_ayrilir(claims: RedisClaims) -> None:
    message_id = uuid.uuid4()

    assert await claims.claim(message_id) is True
    assert await claims.claim(message_id) is False
    assert await claims.claim(uuid.uuid4()) is True


async def test_ayni_anda_gelen_isteklerden_yalnizca_biri_kazanir(redis_url: str) -> None:
    # Her istek servisin ayrı bir kopyasına düşmüş gibi kendi bağlantısını kullanır.
    copies = [RedisClaims(redis_url) for _ in range(10)]
    message_id = uuid.uuid4()

    results = await asyncio.gather(*(copy.claim(message_id) for copy in copies))

    assert sorted(results) == [False] * 9 + [True]
    for copy in copies:
        await copy.aclose()


async def test_kayit_bir_gun_sonra_silinir(claims: RedisClaims, redis_url: str) -> None:
    message_id = uuid.uuid4()
    await claims.claim(message_id)

    async with Redis.from_url(redis_url) as redis:
        (key,) = [key async for key in redis.scan_iter(match=f"*{message_id}*")]
        assert key == f"model:completion:{message_id}".encode()
        assert 86_390 <= await redis.ttl(key) <= 86_400


# Havuz 50 bağlantı açar, kalan istekleri sıraya alır. Takım büyükken bu sırada başlayan tam bir
# çöp toplama turu olay döngüsünü 2 saniyeden uzun durdurup bağlanma süresini dolduruyordu.
@pytest.mark.usefixtures("no_gc_pause")
async def test_cok_sayida_mesaj_ayni_anda_ayrilir(claims: RedisClaims) -> None:
    claimed = await asyncio.gather(*(claims.claim(uuid.uuid4()) for _ in range(500)))

    assert claimed == [True] * 500


async def test_redise_ulasilamazsa_hata_verilir() -> None:
    claims = RedisClaims("redis://:gizli@127.0.0.1:1")

    with pytest.raises(ClaimsUnavailableError) as error:
        await claims.claim(uuid.uuid4())

    assert "gizli" not in str(error.value)
    await claims.aclose()


async def test_cevabi_kaybolan_istek_tekrar_gonderilmez() -> None:
    """Redis mesajı ayırdı ama cevabı yolda kayboldu.

    İstek kendiliğinden tekrarlansaydı ikincisi "zaten var" derdi ve hiç cevap üretilmemiş bir
    mesaj tekrar sanılırdı.
    """
    commands = 0

    async def _drop_the_answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal commands
        while data := await reader.read(1_000):
            if b"model:completion:" in data:
                commands += 1
                break
            # Bağlantı açılırken gönderilen tanışma komutları (ör. CLIENT SETINFO).
            writer.write(b"+OK\r\n" * data.count(b"\r\n*") + b"+OK\r\n")
        writer.close()

    server = await asyncio.start_server(_drop_the_answer, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    # Eski protokolün tanışması kısadır, sahte sunucu ona cevap verebilir.
    claims = RedisClaims(f"redis://127.0.0.1:{port}?protocol=2")

    with pytest.raises(ClaimsUnavailableError):
        await claims.claim(uuid.uuid4())

    assert commands == 1
    await claims.aclose()
    server.close()
