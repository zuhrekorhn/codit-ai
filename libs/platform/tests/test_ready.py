"""GET /ready ucu, gerçek PostgreSQL ve Redis ile."""

import asyncio
import logging
from typing import Any

import pytest
from codit_platform import ready
from codit_platform.db import create_engine
from codit_platform.problems import add_problem_handlers
from codit_platform.ready import ready_router
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response

pytestmark = pytest.mark.anyio

# 1 numaralı portu kimse dinlemez, bağlantı hemen reddedilir.
CLOSED_DATABASE = "postgresql+psycopg://kisi:gizli@127.0.0.1:1/yok"
CLOSED_REDIS = "redis://:gizli@127.0.0.1:1"


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


async def _ask(database_url: str, redis_url: str | None = None) -> Response:
    engine = create_engine(database_url)
    app = FastAPI()
    app.include_router(ready_router(engine, redis_url=redis_url))
    add_problem_handlers(app)
    async with AsyncClient(transport=ASGITransport(app), base_url="http://servis") as client:
        response = await client.get("/ready")
    await engine.dispose()
    return response


async def test_hepsine_ulasan_servis_hazirdir(empty_database_url: str, redis_url: str) -> None:
    response = await _ask(empty_database_url, redis_url)

    assert (response.status_code, response.json()) == (200, {"status": "ok"})


async def test_redis_kullanmayan_servis_yalnizca_veritabanina_bakar(
    empty_database_url: str,
) -> None:
    assert (await _ask(empty_database_url)).status_code == 200


async def test_veritabani_kapaliysa_hazir_degildir(
    redis_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        response = await _ask(CLOSED_DATABASE, redis_url)

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")
    assert _failed(caplog) == ["database"]


async def test_redis_kapaliysa_hazir_degildir(
    empty_database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        response = await _ask(empty_database_url, CLOSED_REDIS)

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")
    assert _failed(caplog) == ["redis"]


async def test_baglanti_bilgisi_cevaba_ve_loga_yazilmaz(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        response = await _ask(CLOSED_DATABASE, CLOSED_REDIS)

    assert sorted(_failed(caplog)) == ["database", "redis"]
    written = response.text + str([record.__dict__ for record in caplog.records])
    assert "gizli" not in written
    assert "127.0.0.1" not in written


async def test_cevap_vermeyen_redis_ucu_asili_birakmaz(
    empty_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ready, "TIMEOUT_SECONDS", 0.5)
    release = asyncio.Event()

    async def _stay_silent(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await release.wait()
        writer.close()

    server = await asyncio.start_server(_stay_silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with asyncio.timeout(5):
        response = await _ask(empty_database_url, f"redis://127.0.0.1:{port}")
    release.set()
    server.close()

    assert response.status_code == 503


def _failed(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Log'a yazılan, ulaşılamayan parçalar."""
    return [
        record.__dict__["dependency"]
        for record in caplog.records
        if record.message == "ready.dependency_unavailable"
    ]
