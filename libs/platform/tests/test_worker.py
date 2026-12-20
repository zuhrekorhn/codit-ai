"""Worker'ların düzenli işleri."""

import asyncio

import pytest
from codit_platform.worker import run_every

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_hata_veren_ya_da_asili_kalan_tur_sonrakini_durdurmaz(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stop, turns = asyncio.Event(), 0

    async def job() -> None:
        nonlocal turns
        turns += 1
        if turns == 1:
            raise RuntimeError("gizli ayrıntı")
        if turns == 2:
            await asyncio.sleep(60)
        stop.set()

    async with asyncio.timeout(5):
        await run_every(0.01, job, stop, name="deneme", turn_timeout=0.1)

    assert turns == 3
    failed = [r.__dict__ for r in caplog.records if r.message == "periodic.turn_failed"]
    assert [(r["job"], r["error"]) for r in failed] == [
        ("deneme", "RuntimeError"),
        ("deneme", "TimeoutError"),
    ]


async def test_ilk_tur_istenirse_gec_baslar() -> None:
    stop, turns = asyncio.Event(), 0

    async def job() -> None:
        nonlocal turns
        turns += 1

    # İlk tur gelmeden durması istenirse iş hiç çalışmaz, worker da beklemeden kapanır.
    asyncio.get_running_loop().call_later(0.05, stop.set)
    async with asyncio.timeout(5):
        await run_every(0.01, job, stop, name="deneme", first_after=3600)

    assert turns == 0


async def test_durma_istenince_sonraki_tur_beklenmez() -> None:
    stop = asyncio.Event()

    async def job() -> None:
        stop.set()

    async with asyncio.timeout(5):
        await run_every(3600, job, stop, name="deneme")
