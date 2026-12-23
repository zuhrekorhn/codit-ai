"""Yöneticinin "Dene" isteğinin (model.tried) ham kayda ve günlük özete yazılması."""

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from codit_platform.consumer import Outcome, process_event
from sqlalchemy import Row, Table, select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import processed_events, usage_daily, usage_records
from usage_service.worker import HANDLERS

pytestmark = pytest.mark.anyio
ANSWERED = "model.tried.v1/valid-answered"
TIMEOUT = "model.tried.v1/valid-timeout"
TRIAL_MESSAGE = "message.completed.v1/valid-trial"
# services/usage/SCHEMA.md, Yönetici denemesi.
ADMIN = uuid.UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")


async def _process(engine: AsyncEngine, body: bytes) -> Outcome:
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _rows(engine: AsyncEngine, table: Table) -> list[Row[Any]]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(table))).all())


async def test_deneme_yonetici_kaydi_olarak_yazilir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    body = make_event(ANSWERED)

    assert await _process(engine, body) is Outcome.ACK

    (record,) = await _rows(engine, usage_records)
    payload = json.loads(body)["payload"]
    assert (record.source, str(record.ref_id)) == ("admin", payload["try_id"])
    # Yöneticinin kimliği hiçbir yerde yazmaz.
    assert (record.workspace_id, record.user_id, record.trial_session_id) == (ADMIN, None, None)
    assert (record.status, record.finish_reason, record.selection_mode) == (
        "completed",
        "stop",
        None,
    )
    assert (record.input_tokens, record.output_tokens, record.reasoning_tokens) == (25, 30, 12)
    # Tamamını platform öder, sayı sağlayıcıdan geldiği için tahmin yoktur.
    assert (record.cost, record.platform_cost, record.estimated_cost) == (52_500, 52_500, 0)
    assert (record.latency_ms, record.reasoning_effort) == (1_840, "low")


async def test_soru_setinin_sorusu_tek_denemeden_ayrilir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    before = json.loads(make_event(ANSWERED))
    before["payload"].pop("purpose", None)
    await _process(engine, json.dumps(before).encode())
    await _process(engine, make_event(ANSWERED, purpose="eval"))

    # Alan eklenmeden önce yazılmış olay tek denemedir.
    records = await _rows(engine, usage_records)
    assert sorted(str(record.purpose) for record in records) == ["eval", "try"]


async def test_olcum_betiginin_istegi_adiyla_kaydedilir_ve_sayilir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    await _process(engine, make_event("model.tried.v1/valid-script", cost=70))

    (record,) = await _rows(engine, usage_records)
    assert (record.purpose, record.run_name) == ("script", "Uzun sohbet, 144.000 token")
    (day,) = await _rows(engine, usage_daily)
    assert (day.workspace_id, day.request_count, day.total_cost) == (ADMIN, 1, 70)


async def test_gorsel_istegi_kontrolunun_tutari_toplanir_ama_sayilmaz(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    await _process(engine, make_event(ANSWERED, purpose="route", cost=70))
    await _process(engine, make_event(TIMEOUT, purpose="route"))

    records = await _rows(engine, usage_records)
    assert [record.purpose for record in records] == ["route", "route"]
    days = await _rows(engine, usage_daily)
    assert sum(day.total_cost for day in days) == sum(day.platform_cost for day in days) == 70
    # Her mesajda bir kontrol olur. Sayılsaydı panel onları yönetici denemesi diye gösterirdi.
    counts = [(day.request_count, day.failed_count, day.unknown_cost_count) for day in days]
    assert set(counts) == {(0, 0, 0)}


async def test_sohbet_ozetinin_tutari_toplanir_ama_istek_sayilmaz(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    await _process(engine, make_event(ANSWERED, purpose="summary", cost=70))
    await _process(engine, make_event(TIMEOUT, purpose="summary"))

    days = await _rows(engine, usage_daily)
    assert sum(day.total_cost for day in days) == sum(day.platform_cost for day in days) == 70
    counts = [(day.request_count, day.failed_count) for day in days]
    assert set(counts) == {(0, 0)}
    # Özet yönlendirmeden pahalıdır, tutarı öğrenilemeyen özet panelde eksik görünmeli.
    assert sum(day.unknown_cost_count for day in days) == 1


async def test_tahmini_sayili_denemenin_tutari_tahmindir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    notes = ["counted_text", "cost_unknown"]
    await _process(engine, make_event(ANSWERED, usage_estimated=True, cost_notes=notes))

    (record,) = await _rows(engine, usage_records)
    assert (record.cost, record.estimated_cost, record.cost_notes) == (52_500, 52_500, notes)


@pytest.mark.parametrize("error_code", ["timeout", None], ids=["hata", "cevap-var-sayi-yok"])
async def test_tutari_bilinmeyen_deneme_de_kaydedilir(
    engine: AsyncEngine, make_event: Callable[..., bytes], error_code: str | None
) -> None:
    finish_reason = "stop" if error_code is None else None
    body = make_event(TIMEOUT, error_code=error_code, finish_reason=finish_reason)

    assert await _process(engine, body) is Outcome.ACK

    (record,) = await _rows(engine, usage_records)
    assert (record.error_code, record.input_tokens, record.cost) == (error_code, None, 0)
    assert record.cost_notes == ["cost_unknown"]
    (day,) = await _rows(engine, usage_daily)
    assert (day.request_count, day.unknown_cost_count) == (1, 1)


async def test_denemeler_ozette_misafirlerin_satirina_karismaz(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    guest = json.loads(make_event(TRIAL_MESSAGE))
    model_id, when = guest["payload"]["model_id"], guest["occurred_at"]
    await _process(engine, json.dumps(guest).encode())
    await _process(engine, make_event(ANSWERED, occurred_at=when, model_id=model_id))
    await _process(engine, make_event(TIMEOUT, occurred_at=when, model_id=model_id))

    days = {day.workspace_id: day for day in await _rows(engine, usage_daily)}

    assert days.keys() == {None, ADMIN}
    assert (days[None].request_count, days[None].failed_count) == (1, 0)
    assert days[None].total_cost == guest["payload"]["cost"]
    tries = days[ADMIN]
    assert (tries.request_count, tries.failed_count) == (2, 1)
    assert (tries.total_cost, tries.platform_cost) == (52_500, 52_500)


async def test_ayni_denemenin_olayi_bir_kez_sayilir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    body = make_event(ANSWERED)

    await _process(engine, body)
    assert await _process(engine, body) is Outcome.ACK

    assert len(await _rows(engine, usage_records)) == 1


async def test_sozlesmeye_uymayan_deneme_olu_mektuba_gider(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    assert await _process(engine, make_event(ANSWERED, cost=-1)) is Outcome.DEAD_LETTER
    assert await _rows(engine, usage_records) == []


async def test_yarida_kalan_deneme_suresi_olmadan_kaydedilir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    await _process(engine, make_event("model.tried.v1/valid-interrupted"))

    (record,) = await _rows(engine, usage_records)
    assert (record.status, record.error_code, record.latency_ms) == ("failed", "interrupted", None)
    assert (record.cost, record.cost_notes) == (0, ["cost_unknown"])
