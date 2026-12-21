"""Biten görsel işinin olayı: gerçek PostgreSQL ile, worker'ın işlediği gibi."""

import asyncio
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from codit_platform.consumer import Outcome, process_event
from sqlalchemy import Table, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.credit_ledger import SqlCreditLedger
from billing_service.adapters.media_events import settle_media
from billing_service.adapters.reservations import SqlReservations, _open_for_member
from billing_service.adapters.tables import (
    credit_reservations,
    credit_transactions,
    processed_events,
    spendings,
)
from billing_service.domain.reservation import ReservationCancelledError, ReservationRequest

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).parents[3] / "contracts" / "events" / "examples"
HANDLERS = {
    ("media.completed", 1): settle_media,
    ("media.failed", 1): settle_media,
}
WORKSPACE = uuid.uuid4()
# 100 kredi.
ESTIMATE = 10_000_000


def _request(job_id: uuid.UUID) -> ReservationRequest:
    return ReservationRequest("media", job_id, WORKSPACE, None, "image", ESTIMATE, 180)


async def _open(engine: AsyncEngine) -> uuid.UUID:
    job_id = uuid.uuid4()
    await SqlReservations(engine).open(_request(job_id))
    return job_id


def _event(kind: str, example: str, job_id: uuid.UUID, **payload: Any) -> bytes:
    """Sözleşmedeki örnek olay, bu iş için."""
    path = EXAMPLES / f"media.{kind}.v1" / f"{example}.json"
    event = json.loads(path.read_text(encoding="utf-8"))
    event["event_id"] = str(uuid.uuid4())
    event["payload"] |= {"job_id": str(job_id), "workspace_id": str(WORKSPACE)} | payload
    if event["payload"]["reservation_id"] is not None:
        event["payload"]["reservation_id"] = str(uuid.uuid4())
    return json.dumps(event).encode()


def _completed(job_id: uuid.UUID, **payload: Any) -> bytes:
    return _event("completed", "valid-image", job_id, **payload)


def _failed(job_id: uuid.UUID, **payload: Any) -> bytes:
    return _event("failed", "valid", job_id, **payload)


def _not_started(job_id: uuid.UUID) -> bytes:
    return _event("failed", "valid-not-started", job_id)


async def _process(engine: AsyncEngine, body: bytes) -> Outcome:
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _send(engine: AsyncEngine, body: bytes) -> None:
    assert await _process(engine, body) is Outcome.ACK


async def _rows(engine: AsyncEngine, table: Table) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        return [dict(row) for row in (await connection.execute(select(table))).mappings()]


async def _balance(engine: AsyncEngine) -> tuple[int, int]:
    credits_ = await SqlCreditLedger(engine).credits(WORKSPACE)
    return credits_.available, credits_.reserved


async def test_biten_gorselin_gercek_maliyeti_duser(engine: AsyncEngine) -> None:
    job_id = await _open(engine)

    await _send(engine, _completed(job_id, cost=4_399_000))

    [reservation] = await _rows(engine, credit_reservations)
    [spent] = await _rows(engine, credit_transactions)
    [spending] = await _rows(engine, spendings)
    assert (reservation["status"], reservation["actual_millicredits"]) == ("settled", 43_990)
    assert (spent["type"], spent["amount_millicredits"]) == ("spend", -43_990)
    assert (spending["status"], spending["kind"]) == ("reported", "image")
    assert spending["reported_cost"] == 4_399_000
    assert await _balance(engine) == (456_010, 0)


async def test_suresi_dolan_rezervin_gorseli_gec_gelince_kredi_duser(engine: AsyncEngine) -> None:
    job_id = await _open(engine)
    async with engine.begin() as connection:
        await connection.execute(
            update(credit_reservations).values(status="expired", closed_at=datetime.now(UTC))
        )

    await _send(engine, _completed(job_id, cost=1_000_000))

    [reservation] = await _rows(engine, credit_reservations)
    assert (reservation["status"], reservation["actual_millicredits"]) == ("settled", 10_000)


async def test_hata_veren_gorsel_krediyi_geri_verir(engine: AsyncEngine) -> None:
    job_id = await _open(engine)

    await _send(engine, _failed(job_id))

    [reservation] = await _rows(engine, credit_reservations)
    [spending] = await _rows(engine, spendings)
    assert reservation["status"] == "cancelled"
    assert (spending["status"], spending["kind"]) == ("reported", "image")
    assert await _rows(engine, credit_transactions) == []
    assert await _balance(engine) == (500_000, 0)


async def test_baslamayan_isin_acik_rezervi_iptal_edilir(engine: AsyncEngine) -> None:
    job_id = await _open(engine)

    await _send(engine, _not_started(job_id))

    [reservation] = await _rows(engine, credit_reservations)
    assert reservation["status"] == "cancelled"
    assert await _balance(engine) == (500_000, 0)


async def test_rezervi_olmayan_baslamayan_is_iz_birakir(engine: AsyncEngine) -> None:
    job_id = uuid.uuid4()

    await _send(engine, _not_started(job_id))

    [trace] = await _rows(engine, spendings)
    assert (trace["status"], trace["workspace_id"], trace["kind"]) == ("cancelled", None, None)
    with pytest.raises(ReservationCancelledError):
        await SqlReservations(engine).open(_request(job_id))
    assert await _rows(engine, credit_reservations) == []


async def test_iz_yazilirken_acilan_rezerv_iptal_edilir(engine: AsyncEngine) -> None:
    job_id = uuid.uuid4()
    async with engine.begin() as other:
        await _open_for_member(other, _request(job_id), WORKSPACE)
        # Rezerv commit edilmeden olay gelir: önce kayıt görünmez, iz yazmak rezervi bekler.
        closing = asyncio.create_task(_send(engine, _not_started(job_id)))
        await asyncio.sleep(0.5)
        assert not closing.done()
    await closing

    [reservation] = await _rows(engine, credit_reservations)
    [spending] = await _rows(engine, spendings)
    assert reservation["status"] == "cancelled"
    assert spending["workspace_id"] == WORKSPACE
    assert await _balance(engine) == (500_000, 0)


async def test_iptal_izine_gelen_harcama_turuyle_yazilir(engine: AsyncEngine) -> None:
    job_id = uuid.uuid4()
    await SqlReservations(engine).cancel("media", job_id)

    await _send(engine, _event("failed", "valid-save-failed", job_id))

    [spending] = await _rows(engine, spendings)
    assert (spending["status"], spending["kind"]) == ("reported", "image")
    assert spending["workspace_id"] == WORKSPACE
    assert spending["reported_cost"] > 0


async def test_ayni_sonuc_tekrar_gelince_kredi_bir_kez_duser(engine: AsyncEngine) -> None:
    job_id = await _open(engine)
    body = _completed(job_id, cost=1_000_000)
    copy = _completed(job_id, cost=1_000_000)

    outcomes = await asyncio.gather(*(_process(engine, b) for b in (body, body, copy, copy)))

    assert {*outcomes, await _process(engine, _failed(job_id))} == {Outcome.ACK}
    assert await _balance(engine) == (490_000, 0)


async def test_kaydi_kaybolan_is_log_a_yazilir_iz_birakmaz(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    await _send(engine, _failed(uuid.uuid4()))

    assert [r.levelname for r in caplog.records if r.message == "billing.unknown_job"] == [
        "WARNING"
    ]
    assert await _rows(engine, spendings) == []
