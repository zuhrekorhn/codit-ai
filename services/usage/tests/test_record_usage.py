"""Gelen mesaj olayının ham kayda ve günlük özete yazılması, gerçek PostgreSQL'de."""

import asyncio
import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from codit_platform.consumer import Outcome, process_event
from sqlalchemy import Row, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import processed_events, usage_daily, usage_records
from usage_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

COMPLETED = "message.completed.v1/valid-member-auto"
AFTER_FALLBACK = "message.completed.v1/valid-member-after-fallback"
FAILED = "message.failed.v1/valid-member-after-fallback"


async def _process(engine: AsyncEngine, body: bytes) -> Outcome:
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _records(engine: AsyncEngine) -> int:
    async with engine.connect() as connection:
        query = select(func.count()).select_from(usage_records)
        return int((await connection.execute(query)).scalar_one())


async def _days(engine: AsyncEngine) -> list[Row[Any]]:
    async with engine.connect() as connection:
        query = select(usage_daily).order_by(usage_daily.c.usage_date)
        return list((await connection.execute(query)).all())


async def test_cevap_ham_kayda_ve_gunluk_ozete_yazilir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    body = make_event(COMPLETED)

    assert await _process(engine, body) is Outcome.ACK

    async with engine.connect() as connection:
        record = (await connection.execute(select(usage_records))).one()
    payload = json.loads(body)["payload"]
    assert str(record.ref_id) == payload["message_id"]
    assert (record.input_tokens, record.output_tokens, record.cost) == (1200, 350, 885_000)
    assert (record.task_type, record.cache_read_per_mtok) == ("coding", 30_000_000)
    assert record.system_prompt_version == "v1"
    assert (record.reasoning_effort, record.reasoning_tokens) == ("low", 128)
    (day,) = await _days(engine)
    assert str(day.workspace_id) == payload["workspace_id"]
    assert (day.request_count, day.failed_count) == (1, 0)
    assert (day.input_tokens, day.output_tokens) == (1200, 350)
    assert (day.total_cost, day.platform_cost) == (885_000, 0)
    assert (day.estimated_cost, day.unknown_cost_count) == (0, 0)


async def test_tekrar_gelen_olay_ikinci_kez_sayilmaz(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    body = make_event(COMPLETED)

    await _process(engine, body)
    assert await _process(engine, body) is Outcome.ACK

    (day,) = await _days(engine)
    assert (await _records(engine), day.request_count, day.total_cost) == (1, 1, 885_000)


async def test_ayni_mesajin_baska_bir_olayi_sayilmaz(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    # Olayın kimliği farklı, mesaj aynı. İlk gelen olay geçerlidir.
    message_id = str(uuid.uuid4())

    await _process(engine, make_event(COMPLETED, message_id=message_id))
    outcome = await _process(engine, make_event(FAILED, message_id=message_id, cost=16_500))

    (day,) = await _days(engine)
    assert outcome is Outcome.ACK
    assert (await _records(engine), day.request_count, day.failed_count) == (1, 1, 0)


async def test_hatanin_butun_tutari_platform_gideridir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    await _process(engine, make_event(COMPLETED))
    await _process(engine, make_event(FAILED, input_tokens=5, cost=16_500))

    (day,) = await _days(engine)
    assert (day.request_count, day.failed_count) == (2, 1)
    # Hatanın 16.500'ü cost'ta, 21.000'i örnekteki platform_cost'tadır.
    assert (day.input_tokens, day.total_cost, day.platform_cost) == (1205, 922_500, 37_500)
    assert (day.estimated_cost, day.unknown_cost_count) == (21_000, 0)


async def test_yedege_gecilen_istekte_her_model_kendi_tutarini_alir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    body = make_event(AFTER_FALLBACK, cost_notes=["failed_attempt", "cost_unknown"])

    await _process(engine, body)

    payload = json.loads(body)["payload"]
    days = {str(day.model_id): day for day in await _days(engine)}
    answered = days.pop(payload["model_id"])
    first = days.pop(payload["fallback_from_model_id"])
    assert not days
    # 885.000 cevabın, 21.000 platformun. 21.000'in 9.000'i ilk modele ait.
    assert (answered.total_cost, answered.platform_cost, answered.estimated_cost) == (
        897_000,
        12_000,
        12_000,
    )
    assert (first.total_cost, first.platform_cost, first.estimated_cost) == (9_000, 9_000, 9_000)
    # İstek bir kez sayılır, token'lar da cevabı veren modelindir.
    assert (answered.request_count, answered.unknown_cost_count) == (1, 1)
    assert (first.request_count, first.failed_count, first.unknown_cost_count) == (0, 0, 0)
    assert (first.input_tokens, first.output_tokens) == (0, 0)


async def test_iki_modelin_birbirine_yedek_oldugu_istekler_kilitlenmez(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    pair = [str(uuid.UUID(int=number)) for number in (1, 2)]
    bodies = [
        make_event(AFTER_FALLBACK, model_id=model, fallback_from_model_id=first)
        for model, first in (pair, reversed(pair))
        for _ in range(5)
    ]

    outcomes = await asyncio.gather(*(_process(engine, body) for body in bodies))

    assert set(outcomes) == {Outcome.ACK}
    assert [(day.request_count, day.total_cost) for day in await _days(engine)] == [
        (5, 5 * 906_000)
    ] * 2


async def test_tutari_bilinmeyen_kayitlar_ozette_sayilir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    # Örnekte cost_notes yok ve token sayıları boş. Tutar 0 görünür ama kesin değildir.
    for _ in range(2):
        await _process(engine, make_event("message.failed.v1/valid-trial-model-unavailable"))

    (day,) = await _days(engine)
    assert (day.total_cost, day.unknown_cost_count) == (0, 2)
    async with engine.connect() as connection:
        notes = (await connection.execute(select(usage_records.c.cost_notes))).scalars().all()
    assert notes == [["cost_unknown"], ["cost_unknown"]]


async def test_saglayiciya_ulasmayan_hata_token_eklemez(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    await _process(engine, make_event("message.failed.v1/valid-trial-model-unavailable"))

    (day,) = await _days(engine)
    assert (day.workspace_id, day.request_count, day.failed_count) == (None, 1, 1)
    assert (day.input_tokens, day.output_tokens, day.total_cost) == (0, 0, 0)


async def test_gun_degisince_yeni_ozet_satiri_acilir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    for occurred_at in ("2026-12-10T20:59:59Z", "2026-12-10T21:00:00Z"):
        await _process(engine, make_event(COMPLETED, occurred_at=occurred_at))

    assert [str(day.usage_date) for day in await _days(engine)] == ["2026-12-10", "2026-12-11"]


async def test_ayni_anda_gelen_cevaplarin_hepsi_sayilir(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    # Worker aynı anda 10 olay işler ve hepsi aynı özet satırını artırabilir. Misafirlerin
    # satırında çalışma alanı boştur, onların da tek satırda toplanması gerekir.
    bodies = [make_event("message.completed.v1/valid-trial") for _ in range(10)]

    outcomes = await asyncio.gather(*(_process(engine, body) for body in bodies))

    (day,) = await _days(engine)
    assert set(outcomes) == {Outcome.ACK}
    assert (day.request_count, day.total_cost) == (10, 249_000)


async def test_bozuk_icerik_kayit_birakmadan_dlqya_gider(
    engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    assert await _process(engine, make_event(COMPLETED, cost=None)) is Outcome.DEAD_LETTER

    assert (await _records(engine), await _days(engine)) == (0, [])
