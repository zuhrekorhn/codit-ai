"""media.completed ve media.failed olaylarının kullanım kaydına yazılması, gerçek PostgreSQL'de."""

import json
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from codit_platform.consumer import Outcome, process_event
from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import processed_events, usage_daily, usage_records
from usage_service.adapters.usage_reports import SqlUsageReports
from usage_service.adapters.usage_requests import SqlUsageRequests
from usage_service.domain.date_range import DateRange
from usage_service.domain.usage_request import RequestFilter
from usage_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "events" / "examples"
MEDIA_EXAMPLES = [
    pytest.param(path.read_bytes(), id=f"{path.parent.name}-{path.stem}")
    for path in sorted(EXAMPLES.glob("media.*/*.json"))
]
# Birim fiyatlı görselin alanları (fal gibi). Token alanları o zaman boştur.
UNIT_PRICED = {
    "pricing": "unit",
    "unit": "image",
    "unit_count": 1,
    "unit_price": 4_000_000,
    "input_tokens": None,
    "output_tokens": None,
    "input_per_mtok": None,
    "output_per_mtok": None,
}


def _event(example: str, **payload: Any) -> bytes:
    event = json.loads((EXAMPLES / f"{example}.json").read_text(encoding="utf-8"))
    event["event_id"] = str(uuid.uuid4())
    event["payload"] |= {"job_id": str(uuid.uuid4())} | payload
    return json.dumps(event).encode()


async def _process(engine: AsyncEngine, body: bytes) -> Outcome:
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _record(engine: AsyncEngine, body: bytes) -> Row[Any]:
    assert await _process(engine, body) is Outcome.ACK
    async with engine.connect() as connection:
        return (await connection.execute(select(usage_records))).one()


async def _day(engine: AsyncEngine) -> Row[Any]:
    async with engine.connect() as connection:
        return (await connection.execute(select(usage_daily))).one()


async def test_biten_gorsel_kayda_ve_gunluk_ozete_yazilir(engine: AsyncEngine) -> None:
    body = _event("media.completed.v1/valid-image")

    record = await _record(engine, body)

    payload = json.loads(body)["payload"]
    assert (record.source, str(record.ref_id)) == ("media", payload["job_id"])
    assert (record.status, record.error_code) == ("completed", None)
    assert (record.input_tokens, record.output_tokens) == (payload["input_tokens"], 1_449)
    assert (record.input_per_mtok, record.output_per_mtok) == (500_000_000, 3_000_000_000)
    assert (record.unit, record.unit_count, record.unit_price) == (None, None, None)
    assert (record.cost, record.platform_cost) == (4_364_000, 0)
    assert record.selection_mode is None
    day = await _day(engine)
    assert (day.request_count, day.failed_count, day.output_tokens) == (1, 0, 1_449)
    assert (day.total_cost, day.unit_count, day.media_count) == (4_364_000, 0, 1)


async def test_dashboard_tamamlanan_gorselleri_sayar(engine: AsyncEngine) -> None:
    occurred = {"occurred_at": "2026-12-21T09:00:00Z"}
    for example in ("media.completed.v1/valid-image", "media.failed.v1/valid"):
        event = json.loads(_event(example))
        event |= occurred
        assert await _process(engine, json.dumps(event).encode()) is Outcome.ACK

    day = date(2026, 12, 21)
    [row] = await SqlUsageReports(engine).by_day_and_model(DateRange(day, day))
    assert (row.request_count, row.failed_count, row.media_count) == (2, 1, 1)
    requests = await SqlUsageRequests(engine).latest(
        RequestFilter(days=DateRange(day, day)), after=None, limit=10
    )
    assert {request.source for request in requests} == {"media"}


async def test_birim_fiyatli_gorsel_birimiyle_yazilir(engine: AsyncEngine) -> None:
    record = await _record(engine, _event("media.completed.v1/valid-image", **UNIT_PRICED))

    assert (record.unit, record.unit_count, record.unit_price) == ("image", 1, 4_000_000)
    assert (record.input_tokens, record.input_per_mtok) == (None, None)
    assert (await _day(engine)).unit_count == 1


async def test_kaydedilemeyen_gorselin_tutari_platform_gideridir(engine: AsyncEngine) -> None:
    record = await _record(engine, _event("media.failed.v1/valid-save-failed"))

    assert (record.status, record.error_code) == ("failed", "save_failed")
    assert record.cost == record.platform_cost > 0
    day = await _day(engine)
    assert (day.failed_count, day.media_count) == (1, 0)


async def test_baslamayan_isin_fiyati_sayisiz_kalmaz(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")

    record = await _record(engine, _event("media.failed.v1/valid-not-started"))

    # Token sayısı yokken fiyat da yazılmaz, kayıt ya hepsini ya hiçbirini taşır.
    assert (record.input_tokens, record.output_tokens) == (None, None)
    assert (record.input_per_mtok, record.output_per_mtok) == (None, None)
    assert "usage.partial_quantity" in [r.message for r in caplog.records]


async def test_tek_token_sayisi_bilinen_hata_sayisiz_yazilir(engine: AsyncEngine) -> None:
    body = _event("media.failed.v1/valid", input_tokens=21, output_tokens=None)

    record = await _record(engine, body)

    assert (record.input_tokens, record.output_tokens, record.input_per_mtok) == (None, None, None)


async def test_adedi_bilinmeyen_birimli_hata_birimsiz_yazilir(engine: AsyncEngine) -> None:
    body = _event("media.failed.v1/valid", **UNIT_PRICED | {"unit_count": None})

    record = await _record(engine, body)

    assert (record.unit, record.unit_count, record.unit_price) == (None, None, None)


async def test_tekrar_gelen_olay_ikinci_kez_sayilmaz(engine: AsyncEngine) -> None:
    body = _event("media.completed.v1/valid-image")
    copy = json.loads(body) | {"event_id": str(uuid.uuid4())}

    for event in (body, body, json.dumps(copy).encode()):
        assert await _process(engine, event) is Outcome.ACK

    assert (await _day(engine)).request_count == 1


@pytest.mark.parametrize("body", MEDIA_EXAMPLES)
async def test_sozlesmedeki_her_ornek_kaydedilir(engine: AsyncEngine, body: bytes) -> None:
    assert await _process(engine, body) is Outcome.ACK


async def test_gorselin_tutari_anahtara_yazilir(engine: AsyncEngine) -> None:
    key_costs = [{"key_id": str(uuid.uuid4()), "cost": 4_000}]

    record = await _record(engine, _event("media.completed.v1/valid-image", key_costs=key_costs))

    assert record.key_costs == key_costs
