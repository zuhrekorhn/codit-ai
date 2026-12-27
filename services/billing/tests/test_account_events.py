"""Hesap silme olayı: migration'ları uygulanmış gerçek PostgreSQL ile.

Defteri koruyan tetikleyici yalnızca migration'da var, tablo tanımında yok.
"""

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from codit_platform.consumer import Outcome, process_event
from codit_platform.db import create_engine
from sqlalchemy import Table, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.credit_ledger import SqlCreditLedger
from billing_service.adapters.reservations import SqlReservations
from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    credit_transactions,
    deleted_accounts,
    processed_events,
    welcome_skips,
)
from billing_service.domain.reservation import ReservationRequest
from billing_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).parents[3]
EXAMPLES = ROOT / "contracts" / "events" / "examples"
FIRST, SECOND = uuid.uuid4(), uuid.uuid4()
USER = uuid.uuid4()


@pytest.fixture
def migrated_url(monkeypatch: pytest.MonkeyPatch, empty_database_url: str) -> str:
    monkeypatch.setenv("BILLING_DATABASE_URL", empty_database_url)
    command.upgrade(Config(toml_file=ROOT / "services" / "billing" / "pyproject.toml"), "head")
    return empty_database_url


@pytest.fixture
async def migrated(migrated_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(migrated_url)
    yield engine
    await engine.dispose()


def _event(example: str, **payload: Any) -> bytes:
    event = json.loads((EXAMPLES / f"{example}.json").read_text(encoding="utf-8"))
    event["event_id"] = str(uuid.uuid4())
    event["payload"] |= payload
    return json.dumps(event).encode()


async def _delete(engine: AsyncEngine, *workspace_ids: uuid.UUID) -> Outcome:
    ids = [str(workspace_id) for workspace_id in workspace_ids]
    body = _event("user.deleted.v1/valid", user_id=str(USER), workspace_ids=ids)
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _grant(engine: AsyncEngine, workspace_id: uuid.UUID, note: str | None) -> uuid.UUID:
    grant_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            insert(credit_grants).values(
                id=grant_id,
                workspace_id=workspace_id,
                source="adjustment",
                amount_millicredits=5_000,
                note=note,
            )
        )
    return grant_id


async def _rows(engine: AsyncEngine, table: Table) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        return [dict(row) for row in (await connection.execute(select(table))).mappings()]


async def test_hesap_silinince_notlar_gider_defter_kalir(migrated: AsyncEngine) -> None:
    grant_id = await _grant(migrated, FIRST, "Ayşe Hanım'a telafi")
    await _grant(migrated, FIRST, None)
    other = uuid.uuid4()
    await _grant(migrated, other, "Başka hesap")
    async with migrated.begin() as connection:
        await connection.execute(
            insert(credit_transactions).values(
                workspace_id=FIRST,
                grant_id=grant_id,
                type="revoke",
                amount_millicredits=-1_000,
                note="Ayşe Hanım istemedi",
            )
        )

    assert await _delete(migrated, SECOND, FIRST, FIRST) is Outcome.ACK

    closed = await _rows(migrated, deleted_accounts)
    assert {(row["workspace_id"], row["user_id"]) for row in closed} == {
        (FIRST, USER),
        (SECOND, USER),
    }
    grants = await _rows(migrated, credit_grants)
    assert [row["note"] for row in grants if row["workspace_id"] == FIRST] == [None, None]
    assert [row["note"] for row in grants if row["workspace_id"] == other] == ["Başka hesap"]
    [revoked] = await _rows(migrated, credit_transactions)
    assert (revoked["note"], revoked["amount_millicredits"]) == (None, -1_000)


async def test_silme_olayi_tekrar_gelirse_bir_sey_degismez(migrated: AsyncEngine) -> None:
    await _grant(migrated, FIRST, "Telafi")

    assert await _delete(migrated, FIRST) is Outcome.ACK
    before = await _rows(migrated, deleted_accounts)
    assert await _delete(migrated, FIRST) is Outcome.ACK

    assert await _rows(migrated, deleted_accounts) == before


async def test_silmeden_sonra_biten_cevap_krediden_duser(migrated: AsyncEngine) -> None:
    ref_id = uuid.uuid4()
    await SqlReservations(migrated).open(
        ReservationRequest("chat", ref_id, FIRST, None, None, 10_000_000, 300)
    )
    await _delete(migrated, FIRST)

    body = _event(
        "message.completed.v1/valid-member-auto",
        message_id=str(ref_id),
        workspace_id=str(FIRST),
        cost=1_000,
        cost_notes=[],
    )

    assert await process_event(migrated, processed_events, body, {}, HANDLERS) is Outcome.ACK
    [reservation] = await _rows(migrated, credit_reservations)
    assert (reservation["status"], reservation["actual_millicredits"]) == ("settled", 10)


async def test_hesabi_silinen_alana_hos_geldin_kredisi_yazilmaz(migrated: AsyncEngine) -> None:
    await _delete(migrated, FIRST)

    assert (await SqlCreditLedger(migrated).credits(FIRST)).available == 0


async def test_eksik_silme_olayi_olu_mektup_kuyruguna_gider(migrated: AsyncEngine) -> None:
    body = _event("user.deleted.v1/valid", workspace_ids=None)

    outcome = await process_event(migrated, processed_events, body, {}, HANDLERS)

    assert outcome is Outcome.DEAD_LETTER


async def test_hesap_silinince_kredi_kapaliyken_geldigi_kaydi_da_silinir(
    migrated: AsyncEngine,
) -> None:
    other = uuid.uuid4()
    async with migrated.begin() as connection:
        await connection.execute(
            insert(welcome_skips), [{"workspace_id": id_} for id_ in (FIRST, other)]
        )

    await _delete(migrated, FIRST)

    assert [row["workspace_id"] for row in await _rows(migrated, welcome_skips)] == [other]
