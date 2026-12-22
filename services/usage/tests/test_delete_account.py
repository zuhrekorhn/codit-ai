"""Hesap silinince kullanım kayıtlarının isimsizleşmesi, gerçek PostgreSQL'de."""

import asyncio
import json
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from codit_platform.cleanup import clean_up
from codit_platform.consumer import Outcome, process_event
from sqlalchemy import Row, Table, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.cleanup import cleanup_steps
from usage_service.adapters.tables import (
    deleted_accounts,
    processed_events,
    usage_daily,
    usage_records,
)
from usage_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

SEARCHED = "message.completed.v1/valid-member-web-search"
COMPLETED = "message.completed.v1/valid-member-auto"
FAILED = "message.failed.v1/valid-member-after-fallback"
TRIAL = "message.completed.v1/valid-trial"
# SCHEMA.md'deki "silinmiş hesap" sabiti.
DELETED = uuid.UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")

MakeEvent = Callable[..., bytes]


class Person:
    """Kimliği olan bir kullanıcı ve kişisel alanı."""

    def __init__(self) -> None:
        self.user_id, self.workspace_id = uuid.uuid4(), uuid.uuid4()

    @property
    def owner(self) -> dict[str, str]:
        return {"user_id": str(self.user_id), "workspace_id": str(self.workspace_id)}


def _user_deleted(person: Person, make_event: MakeEvent) -> bytes:
    workspace_ids = [str(person.workspace_id)]
    return make_event(
        "user.deleted.v1/valid", user_id=str(person.user_id), workspace_ids=workspace_ids
    )


async def _process(engine: AsyncEngine, body: bytes) -> Outcome:
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _rows(engine: AsyncEngine, table: Table) -> list[Row[Any]]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(table))).all())


async def _clean(engine: AsyncEngine) -> None:
    async with asyncio.timeout(10):
        await clean_up(cleanup_steps(engine), asyncio.Event())


async def test_silinen_hesabin_kayitlari_isimsizlesir_sayilari_kalir(
    engine: AsyncEngine, make_event: MakeEvent
) -> None:
    ayse = Person()
    await _process(engine, make_event(COMPLETED, **ayse.owner))

    assert await _process(engine, _user_deleted(ayse, make_event)) is Outcome.ACK

    (record,) = await _rows(engine, usage_records)
    assert (record.user_id, record.workspace_id) == (DELETED, DELETED)
    assert (record.input_tokens, record.output_tokens, record.cost) == (1200, 350, 885_000)
    (day,) = await _rows(engine, usage_daily)
    assert day.workspace_id == DELETED
    assert (day.request_count, day.input_tokens, day.total_cost) == (1, 1200, 885_000)
    (account,) = await _rows(engine, deleted_accounts)
    assert (account.workspace_id, account.user_id) == (ayse.workspace_id, ayse.user_id)


async def test_baska_hesaba_ve_misafire_dokunulmaz(
    engine: AsyncEngine, make_event: MakeEvent
) -> None:
    ayse, mehmet = Person(), Person()
    await _process(engine, make_event(COMPLETED, **mehmet.owner))
    await _process(engine, make_event(TRIAL))

    await _process(engine, _user_deleted(ayse, make_event))

    expected = {mehmet.workspace_id, None}
    assert {row.workspace_id for row in await _rows(engine, usage_records)} == expected
    assert {row.workspace_id for row in await _rows(engine, usage_daily)} == expected


async def test_silinen_hesaplarin_ayni_gundeki_kullanimi_tek_satirda_toplanir(
    engine: AsyncEngine, make_event: MakeEvent
) -> None:
    ayse, mehmet = Person(), Person()
    model_id = str(uuid.uuid4())
    for person in (ayse, mehmet):
        await _process(engine, make_event(COMPLETED, model_id=model_id, **person.owner))
    failed = {"model_id": model_id, "input_tokens": 5, "cost": 16_500}
    failed["cost_notes"] = ["cost_unknown"]
    await _process(engine, make_event(FAILED, **failed, **mehmet.owner))

    await _process(engine, _user_deleted(ayse, make_event))
    await _process(engine, _user_deleted(mehmet, make_event))

    (day,) = await _rows(engine, usage_daily)
    assert (day.workspace_id, day.request_count, day.failed_count) == (DELETED, 3, 1)
    assert (day.input_tokens, day.total_cost, day.platform_cost) == (2405, 1_807_500, 37_500)
    assert (day.estimated_cost, day.unknown_cost_count) == (21_000, 1)


async def test_silinen_hesaplarin_aramalari_da_toplanir(
    engine: AsyncEngine, make_event: MakeEvent
) -> None:
    ayse, mehmet = Person(), Person()
    model_id = str(uuid.uuid4())
    for person in (ayse, mehmet):
        await _process(engine, make_event(SEARCHED, model_id=model_id, **person.owner))
        await _process(engine, _user_deleted(person, make_event))

    (day,) = await _rows(engine, usage_daily)
    assert (day.web_search_calls, day.web_search_cost) == (4, 4_000_000)


async def test_birden_fazla_alani_olan_hesabin_kullanimi_da_toplanir(
    engine: AsyncEngine, make_event: MakeEvent
) -> None:
    user_id, spaces = str(uuid.uuid4()), [str(uuid.uuid4()), str(uuid.uuid4())]
    for workspace_id in spaces:
        await _process(engine, make_event(COMPLETED, user_id=user_id, workspace_id=workspace_id))

    body = make_event("user.deleted.v1/valid", user_id=user_id, workspace_ids=spaces)
    assert await _process(engine, body) is Outcome.ACK

    (day,) = await _rows(engine, usage_daily)
    assert (day.workspace_id, day.request_count, day.total_cost) == (DELETED, 2, 1_770_000)
    assert len(await _rows(engine, deleted_accounts)) == 2


async def test_ayni_silme_ikinci_kez_gelirse_bir_sey_degismez(
    engine: AsyncEngine, make_event: MakeEvent
) -> None:
    ayse = Person()
    await _process(engine, make_event(COMPLETED, **ayse.owner))
    body = _user_deleted(ayse, make_event)
    await _process(engine, body)
    tables = (usage_records, usage_daily, deleted_accounts)
    before = [await _rows(engine, table) for table in tables]

    assert await _process(engine, body) is Outcome.ACK
    # Aynı silme başka bir olay kimliğiyle de gelebilir.
    assert await _process(engine, _user_deleted(ayse, make_event)) is Outcome.ACK

    assert [await _rows(engine, table) for table in tables] == before


async def test_silmeden_sonra_gelen_kullanim_da_isimsizlesir(
    engine: AsyncEngine, make_event: MakeEvent
) -> None:
    ayse, mehmet = Person(), Person()
    model_id = str(uuid.uuid4())
    await _process(engine, make_event(COMPLETED, model_id=model_id, **ayse.owner))
    await _process(engine, _user_deleted(ayse, make_event))
    await _process(engine, make_event(COMPLETED, model_id=model_id, **ayse.owner))
    await _process(engine, make_event(COMPLETED, model_id=model_id, **mehmet.owner))

    await _clean(engine)

    records = [row.user_id for row in await _rows(engine, usage_records)]
    assert sorted(records) == sorted([DELETED, DELETED, mehmet.user_id])
    days = {row.workspace_id: row.request_count for row in await _rows(engine, usage_daily)}
    assert days == {DELETED: 2, mehmet.workspace_id: 1}


async def test_silme_ile_ayni_anda_gelen_kullanim_kaybolmaz(
    engine: AsyncEngine, make_event: MakeEvent
) -> None:
    ayse = Person()
    model_id = str(uuid.uuid4())
    bodies = [make_event(COMPLETED, model_id=model_id, **ayse.owner) for _ in range(8)]
    bodies.insert(4, _user_deleted(ayse, make_event))

    outcomes = await asyncio.gather(*(_process(engine, body) for body in bodies))
    await _clean(engine)

    assert set(outcomes) == {Outcome.ACK}
    assert {row.user_id for row in await _rows(engine, usage_records)} == {DELETED}
    (day,) = await _rows(engine, usage_daily)
    assert (day.workspace_id, day.request_count, day.total_cost) == (DELETED, 8, 7_080_000)


async def test_temizlik_doksan_gunden_once_silinen_hesaba_bakmaz(
    engine: AsyncEngine, make_event: MakeEvent
) -> None:
    ayse = Person()
    await _process(engine, _user_deleted(ayse, make_event))
    async with engine.begin() as connection:
        await connection.execute(
            update(deleted_accounts).values(deleted_at=func.now() - timedelta(days=91))
        )
    await _process(engine, make_event(COMPLETED, **ayse.owner))

    await _clean(engine)

    (record,) = await _rows(engine, usage_records)
    assert record.user_id == ayse.user_id


async def test_silinmis_hesap_kaydi_uc_yil_sonra_silinir(engine: AsyncEngine) -> None:
    old, recent = uuid.uuid4(), uuid.uuid4()
    async with engine.begin() as connection:
        for workspace_id, days in ((old, 1097), (recent, 1095)):
            await connection.execute(
                insert(deleted_accounts).values(
                    workspace_id=workspace_id,
                    user_id=uuid.uuid4(),
                    deleted_at=func.now() - timedelta(days=days),
                )
            )

    await _clean(engine)

    assert [row.workspace_id for row in await _rows(engine, deleted_accounts)] == [recent]


async def test_bozuk_silme_olayi_dlqya_gider(engine: AsyncEngine, make_event: MakeEvent) -> None:
    event = json.loads(make_event("user.deleted.v1/valid"))
    del event["payload"]["workspace_ids"]

    assert await _process(engine, json.dumps(event).encode()) is Outcome.DEAD_LETTER

    assert await _rows(engine, processed_events) == []
