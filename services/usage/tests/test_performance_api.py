"""GET /v1/admin/usage/performance: gerçek uygulama ve PostgreSQL ile."""

import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from codit_platform.auth import current_admin
from codit_platform.problems import add_problem_handlers
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.performance_reports import SqlPerformanceReports
from usage_service.api.performance import performance_router
from usage_service.application.measure_performance import MeasurePerformance
from usage_service.domain.date_range import DateRange
from usage_service.domain.performance import PerformanceRows, ReportTooSlowError

pytestmark = pytest.mark.anyio

URL = "/v1/admin/usage/performance"
MEMBER = "message.completed.v1/valid-member-auto"
FAILED = "message.failed.v1/valid-member-after-fallback"
IMAGE = "media.completed.v1/valid-image"
TRIED = "model.tried.v1/valid-answered"
LUNA, TERRA, FLARE = (str(uuid.UUID(int=number)) for number in (1, 2, 3))
NOTHING = {"measured_count": 0, "p50_ms": None, "p95_ms": None}

type Send = Callable[..., Any]


async def _read(client: AsyncClient, **params: Any) -> dict[str, Any]:
    response = await client.get(URL, params={"from": "2026-12-10", "to": "2026-12-10"} | params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_sohbet_ve_gorselin_suresi_ayri_hesaplanir(
    admin_client: AsyncClient, send: Send
) -> None:
    for seconds in range(1, 21):
        await send(MEMBER, model_id=LUNA, latency_ms=seconds * 1_000)
    await send(IMAGE, model_id=FLARE, latency_ms=90_000)
    await send(TRIED, model_id=LUNA, latency_ms=500_000)

    body = await _read(admin_client)

    chat = {"measured_count": 20, "p50_ms": 10_000, "p95_ms": 19_000}
    media = {"measured_count": 1, "p50_ms": 90_000, "p95_ms": 90_000}
    assert body["totals"] == {"chat": chat, "media": media}
    assert body["days"] == [{"date": "2026-12-10", "chat": chat, "media": media}]
    assert body["models"] == [{"model_id": LUNA} | chat, {"model_id": FLARE} | media]


async def test_hata_ve_durdurulan_cevap_sureye_girmez(
    admin_client: AsyncClient, send: Send
) -> None:
    await send(MEMBER, model_id=LUNA, latency_ms=4_000)
    await send(MEMBER, model_id=LUNA, latency_ms=10, finish_reason="cancelled")
    await send(FAILED, model_id=LUNA, latency_ms=20)

    body = await _read(admin_client)

    assert body["totals"]["chat"] == {"measured_count": 1, "p50_ms": 4_000, "p95_ms": 4_000}
    assert body["cancelled_count"] == 1


async def test_yedege_gecen_istek_modelin_suresine_girmez(
    admin_client: AsyncClient, send: Send
) -> None:
    await send(MEMBER, model_id=TERRA, fallback_from_model_id=LUNA, latency_ms=60_000)

    body = await _read(admin_client)

    assert body["totals"]["chat"]["p50_ms"] == 60_000
    assert body["models"] == []


async def test_hatalar_model_ve_nedene_gore_sayilir(admin_client: AsyncClient, send: Send) -> None:
    await send(FAILED, model_id=LUNA, error_code="timeout")
    await send(FAILED, model_id=LUNA, error_code="timeout")
    await send(FAILED, model_id=None, error_code="model_unavailable")

    body = await _read(admin_client)

    assert body["failures"] == [
        {"model_id": LUNA, "error_code": "timeout", "count": 2},
        {"model_id": None, "error_code": "model_unavailable", "count": 1},
    ]
    summary = await admin_client.get(
        "/v1/admin/usage/summary", params={"from": "2026-12-10", "to": "2026-12-10"}
    )
    assert summary.json()["totals"]["failed_count"] == 3


async def test_gun_istanbula_gore_bos_gun_olcumsuz_doner(
    admin_client: AsyncClient, send: Send
) -> None:
    # İstanbul'da 11 Aralık 00.00.
    await send(MEMBER, "2026-12-10T21:00:00Z", latency_ms=1_000)

    body = await _read(admin_client, to="2026-12-11")

    assert [(day["date"], day["chat"]["measured_count"]) for day in body["days"]] == [
        ("2026-12-10", 0),
        ("2026-12-11", 1),
    ]
    assert body["days"][0]["chat"] == NOTHING


async def test_istenmeyen_model_hicbir_sayiya_girmez(admin_client: AsyncClient, send: Send) -> None:
    await send(MEMBER, model_id=TERRA, latency_ms=1_000)
    await send(MEMBER, model_id=TERRA, latency_ms=1_000, finish_reason="cancelled")
    await send(FAILED, model_id=TERRA)

    body = await _read(admin_client, exclude_model_id=TERRA)

    assert body["totals"] == {"chat": NOTHING, "media": NOTHING}
    assert (body["models"], body["failures"], body["cancelled_count"]) == ([], [], 0)


async def test_sure_sinirini_asan_rapor_yarida_kesilir(engine: AsyncEngine) -> None:
    day = date(2026, 12, 10)
    reports = SqlPerformanceReports(engine, statement_timeout="50ms")
    # Kilitli tabloyu bekleyen sorgu, uzun süren sorgu gibi sınıra takılır.
    async with engine.begin() as other:
        await other.execute(text("LOCK TABLE tbl_usage_records IN ACCESS EXCLUSIVE MODE"))
        with pytest.raises(ReportTooSlowError):
            await reports.read(DateRange(day, day))


async def test_yavas_rapor_yeniden_denenmeyecek_bir_hata_doner() -> None:
    class SlowReports:
        async def read(self, *_: object, **__: object) -> PerformanceRows:
            raise ReportTooSlowError

    app = FastAPI()
    app.include_router(performance_router(MeasurePerformance(SlowReports())))
    app.dependency_overrides[current_admin] = lambda: None
    add_problem_handlers(app)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://usage") as client:
        response = await client.get(URL, params={"from": "2026-12-10", "to": "2026-12-10"})

    assert (response.status_code, response.json()["code"]) == (422, "range_too_slow")
