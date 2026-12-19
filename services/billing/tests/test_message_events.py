"""Biten cevabın olayı: gerçek PostgreSQL ile, worker'ın işlediği gibi."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from codit_platform.consumer import Outcome, process_event
from sqlalchemy import Table, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.credit_ledger import SqlCreditLedger
from billing_service.adapters.message_events import settle_message
from billing_service.adapters.reservations import SqlReservations
from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    credit_transactions,
    processed_events,
    spendings,
)
from billing_service.adapters.workspace import lock_workspace
from billing_service.domain.reservation import ReservationRequest

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).parents[3] / "contracts" / "events" / "examples"
HANDLERS = {
    ("message.completed", 1): settle_message,
    ("message.failed", 1): settle_message,
}
WORKSPACE = uuid.uuid4()
TRIAL = uuid.uuid4()
# 100 kredi.
ESTIMATE = 10_000_000


async def _open(
    engine: AsyncEngine, *, is_guest: bool = False, estimate: int = ESTIMATE
) -> uuid.UUID:
    ref_id = uuid.uuid4()
    workspace_id, trial_session_id = (None, TRIAL) if is_guest else (WORKSPACE, None)
    await SqlReservations(engine).open(
        ReservationRequest("chat", ref_id, workspace_id, trial_session_id, None, estimate, 300)
    )
    return ref_id


def _event(kind: str, ref_id: uuid.UUID, **payload: Any) -> bytes:
    """Sözleşmedeki örnek üye olayı, bu mesaj için."""
    folder = EXAMPLES / f"message.{kind}.v1"
    event = json.loads(sorted(folder.glob("valid-member*.json"))[0].read_text(encoding="utf-8"))
    event["event_id"] = str(uuid.uuid4())
    base = {"message_id": str(ref_id), "workspace_id": str(WORKSPACE), "platform_cost": 0}
    event["payload"] |= base | {"cost_notes": []} | payload
    return json.dumps(event).encode()


async def _process(engine: AsyncEngine, body: bytes) -> Outcome:
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _send(engine: AsyncEngine, kind: str, ref_id: uuid.UUID, **payload: Any) -> None:
    assert await _process(engine, _event(kind, ref_id, **payload)) is Outcome.ACK


async def _rows(engine: AsyncEngine, table: Table) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        return [dict(row) for row in (await connection.execute(select(table))).mappings()]


async def _change(engine: AsyncEngine, table: Table, **values: Any) -> None:
    async with engine.begin() as connection:
        await connection.execute(update(table).values(**values))


async def _balance(engine: AsyncEngine) -> tuple[int, int]:
    credits_ = await SqlCreditLedger(engine).credits(WORKSPACE)
    return credits_.available, credits_.reserved


async def test_biten_cevabin_gercek_maliyeti_duser(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)

    await _send(engine, "completed", ref_id, cost=4_399, platform_cost=700)

    [reservation] = await _rows(engine, credit_reservations)
    [spent] = await _rows(engine, credit_transactions)
    [spending] = await _rows(engine, spendings)
    assert (spent["type"], spent["amount_millicredits"]) == ("spend", -44)
    assert spent["reservation_id"] == reservation["id"]
    assert (reservation["status"], reservation["actual_millicredits"]) == ("settled", 44)
    assert reservation["uncovered_millicredits"] == 0
    # platform_cost krediden düşmez, frene yazılır.
    assert (spending["status"], spending["reported_cost"]) == ("reported", 5_099)
    assert spending["counted_cost"] == 5_099
    assert await _balance(engine) == (499_956, 0)


async def test_hata_veren_cevap_krediyi_geri_verir(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)

    await _send(engine, "failed", ref_id, cost=900, cost_notes=["cost_unknown"])

    [reservation] = await _rows(engine, credit_reservations)
    [spending] = await _rows(engine, spendings)
    assert reservation["status"] == "cancelled"
    assert (spending["reported_cost"], spending["counted_cost"]) == (900, ESTIMATE)
    assert await _rows(engine, credit_transactions) == []
    assert await _balance(engine) == (500_000, 0)


async def test_ayni_sonuc_tekrar_gelince_kredi_bir_kez_duser(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)
    body = _event("completed", ref_id, cost=1_000)
    copy = _event("completed", ref_id, cost=1_000)
    failed = _event("failed", ref_id, cost=0)

    outcomes = await asyncio.gather(*(_process(engine, b) for b in (body, body, copy, copy)))

    assert {*outcomes, await _process(engine, failed)} == {Outcome.ACK}
    assert await _balance(engine) == (499_990, 0)
    assert [row["status"] for row in await _rows(engine, credit_reservations)] == ["settled"]


async def test_ayni_anda_biten_cevaplar_krediyi_eksiye_dusurmez(engine: AsyncEngine) -> None:
    refs = [await _open(engine) for _ in range(5)]

    # Her cevap ayırdığının iki katını tutuyor, ama kalan kredinin hepsi ayrılmış.
    await asyncio.gather(*(_send(engine, "completed", ref, cost=2 * ESTIMATE) for ref in refs))

    assert await _balance(engine) == (0, 0)
    rows = await _rows(engine, credit_reservations)
    assert sum(row["actual_millicredits"] for row in rows) == 500_000
    assert sum(row["uncovered_millicredits"] for row in rows) == 500_000
    assert min(row["actual_millicredits"] for row in rows) >= 100_000


async def test_kredi_ayni_anda_azalirsa_olay_bekler(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)
    [welcome] = await _rows(engine, credit_grants)
    async with engine.begin() as other:
        await lock_workspace(other, WORKSPACE)
        settling = asyncio.create_task(_send(engine, "completed", ref_id, cost=ESTIMATE))
        await asyncio.sleep(0.5)
        # Beklemeseydi kredinin tamamını görüp krediyi eksiye düşürürdü.
        await other.execute(
            insert(credit_transactions).values(
                workspace_id=WORKSPACE,
                grant_id=welcome["id"],
                type="expire",
                amount_millicredits=-450_000,
            )
        )
    await settling

    [reservation] = await _rows(engine, credit_reservations)
    assert reservation["actual_millicredits"] == 50_000
    assert reservation["uncovered_millicredits"] == 50_000


async def test_suresi_dolan_rezervin_cevabi_gec_gelince_kredi_duser(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)
    await _change(engine, credit_reservations, status="expired", closed_at=datetime.now(UTC))

    await _send(engine, "completed", ref_id, cost=1_000)

    assert await _balance(engine) == (499_990, 0)


async def test_suresi_dolan_rezerv_baskasina_ayrilan_krediyi_yemez(engine: AsyncEngine) -> None:
    late = await _open(engine, estimate=50_000_000)
    past = datetime.now(UTC) - timedelta(hours=1)
    # Saatlik iş henüz çalışmadı, durumu hâlâ açık.
    await _change(
        engine, credit_reservations, created_at=past, expires_at=past + timedelta(minutes=15)
    )
    await _open(engine, estimate=40_000_000)

    await _send(engine, "completed", late, cost=50_000_000)

    assert await _balance(engine) == (0, 400_000)
    settled = [r for r in await _rows(engine, credit_reservations) if r["status"] == "settled"]
    assert [(r["actual_millicredits"], r["uncovered_millicredits"]) for r in settled] == [
        (100_000, 400_000)
    ]


async def test_iptal_edilen_rezervde_kredi_dusmez_frene_yazilir(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)
    await SqlReservations(engine).cancel("chat", ref_id)

    await _send(engine, "completed", ref_id, cost=1_000, cost_notes=["cost_unknown"])

    assert await _balance(engine) == (500_000, 0)
    [spending] = await _rows(engine, spendings)
    assert (spending["status"], spending["counted_cost"]) == ("reported", 1_000)


@pytest.mark.parametrize("is_guest", [False, True], ids=["üye", "misafir"])
async def test_iptal_izine_gelen_harcama_sahibiyle_yazilir(
    engine: AsyncEngine, is_guest: bool
) -> None:
    ref_id = uuid.uuid4()
    await SqlReservations(engine).cancel("chat", ref_id)
    owner = {"workspace_id": None, "trial_session_id": str(TRIAL)} if is_guest else {}

    await _send(engine, "completed", ref_id, cost=1_000, **owner)

    [spending] = await _rows(engine, spendings)
    assert spending["workspace_id"] == (None if is_guest else WORKSPACE)
    assert spending["trial_session_id"] == (TRIAL if is_guest else None)
    assert (spending["is_free"], spending["counted_cost"]) == (is_guest, 1_000)


async def test_misafirin_harcamasi_yalnizca_frene_yazilir(engine: AsyncEngine) -> None:
    ref_id = await _open(engine, is_guest=True)
    guest = {"workspace_id": None, "user_id": None, "trial_session_id": str(TRIAL)}

    await _send(engine, "completed", ref_id, cost=1_000, **guest)

    [spending] = await _rows(engine, spendings)
    assert (spending["is_free"], spending["counted_cost"]) == (True, 1_000)
    assert await _rows(engine, credit_transactions) == []


async def test_cevap_surerken_suresi_dolan_kredi_kullanilir(engine: AsyncEngine) -> None:
    now = datetime.now(UTC)
    dying = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            insert(credit_grants).values(
                id=dying,
                workspace_id=WORKSPACE,
                source="adjustment",
                amount_millicredits=200_000,
                granted_at=now - timedelta(days=1),
                expires_at=now + timedelta(seconds=1),
            )
        )
    ref_id = await _open(engine)
    await asyncio.sleep(1.2)

    await _send(engine, "completed", ref_id, cost=ESTIMATE)

    spent = await _rows(engine, credit_transactions)
    assert [(row["grant_id"], row["amount_millicredits"]) for row in spent] == [(dying, -100_000)]


async def test_maliyeti_sifir_olan_cevap_deftere_satir_yazmaz(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)

    await _send(engine, "completed", ref_id, cost=0)

    assert await _rows(engine, credit_transactions) == []
    [reservation] = await _rows(engine, credit_reservations)
    assert (reservation["status"], reservation["actual_millicredits"]) == ("settled", 0)


async def test_kredi_sisteminden_onceki_olay_atlanir(engine: AsyncEngine) -> None:
    event = json.loads(_event("completed", uuid.uuid4(), reservation_id=None))
    # Eski olayda bu alanlar yoktu.
    for field in ("platform_cost", "cost_notes", "reasoning_effort", "reasoning_tokens"):
        event["payload"].pop(field, None)

    assert await _process(engine, json.dumps(event).encode()) is Outcome.ACK
    assert await _rows(engine, spendings) == []


async def test_kaydi_kaybolan_rezerv_log_a_yazilir(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    await _send(engine, "completed", uuid.uuid4(), reservation_id=str(uuid.uuid4()))

    assert [r.levelname for r in caplog.records if r.message == "billing.unknown_job"] == [
        "WARNING"
    ]


@pytest.mark.parametrize("cost", [-1, 1.0, "1"])
async def test_sozlesmeye_uymayan_olay_olu_mektup_kuyruguna_gider(
    engine: AsyncEngine, cost: object
) -> None:
    ref_id = await _open(engine)

    assert await _process(engine, _event("completed", ref_id, cost=cost)) is Outcome.DEAD_LETTER
    assert await _balance(engine) == (400_000, 100_000)
