"""Defter kontrolü: bilerek bozulan satırları gerçek PostgreSQL'de bulur."""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from codit_platform.gauges import LatestGauge
from sqlalchemy import insert, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.ledger_check import check_ledger
from billing_service.adapters.reservations import SqlReservations
from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    credit_transactions,
    daily_spending,
    spendings,
)
from billing_service.domain.daily_spending import spending_day
from billing_service.domain.reservation import ReservationRequest

pytestmark = pytest.mark.anyio

WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")
CLEAN = {"negative_grant": 0, "reservation_mismatch": 0, "missing_result": 0, "counter_drift": 0}


class _Findings(LatestGauge):
    """Ölçüme yazılan sayıları tutar."""

    def __init__(self) -> None:
        self.counts: dict[str, float] = {}

    def set(self, value: float, labels: Any = None) -> None:
        self.counts[labels["check"]] = value


async def _check(engine: AsyncEngine) -> dict[str, float]:
    findings = _Findings()
    await check_ledger(engine, findings=findings)
    return findings.counts


async def _reserve(engine: AsyncEngine) -> uuid.UUID:
    ref_id = uuid.uuid4()
    await SqlReservations(engine).open(
        ReservationRequest("chat", ref_id, WORKSPACE, None, None, 1_000, 300)
    )
    return ref_id


async def _settled(
    engine: AsyncEngine, *, granted: int, actual: int, spent: int | None
) -> uuid.UUID:
    """Bu tutarla kesinleşmiş bir rezerv. spent boşsa hiç düşüş satırı yoktur."""
    now = datetime.now(UTC)
    async with engine.begin() as connection:
        grant_id = await connection.scalar(
            insert(credit_grants)
            .values(workspace_id=WORKSPACE, source="adjustment", amount_millicredits=granted)
            .returning(credit_grants.c.id)
        )
        reservation_id: uuid.UUID = (
            await connection.execute(
                insert(credit_reservations)
                .values(
                    workspace_id=WORKSPACE,
                    source="chat",
                    ref_id=uuid.uuid4(),
                    is_free=False,
                    estimated_millicredits=actual,
                    actual_millicredits=actual,
                    uncovered_millicredits=7,
                    status="settled",
                    expires_at=now + timedelta(minutes=15),
                    closed_at=now,
                )
                .returning(credit_reservations.c.id)
            )
        ).scalar_one()
        if spent is not None:
            await connection.execute(
                insert(credit_transactions).values(
                    workspace_id=WORKSPACE,
                    grant_id=grant_id,
                    type="spend",
                    amount_millicredits=-spent,
                    reservation_id=reservation_id,
                )
            )
    return reservation_id


async def test_dogru_defterde_bulgu_yok(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    await _settled(engine, granted=100, actual=100, spent=100)
    # Hiç kredi düşmeyen ücretsiz cevap.
    await _settled(engine, granted=100, actual=0, spent=None)
    await _reserve(engine)
    await SqlReservations(engine).cancel("chat", await _reserve(engine))

    assert await _check(engine) == CLEAN
    assert "billing.ledger_finding" not in caplog.messages


async def test_eksiye_dusen_kredi_girisi_bulunur(engine: AsyncEngine) -> None:
    await _settled(engine, granted=100, actual=101, spent=101)
    assert await _check(engine) == CLEAN | {"negative_grant": 1}


@pytest.mark.parametrize("spent", [None, 99, 101])
async def test_hareketi_tutmayan_rezerv_bulunur_ve_kimligi_yazilir(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture, spent: int | None
) -> None:
    reservation_id = await _settled(engine, granted=1_000, actual=100, spent=spent)
    with caplog.at_level(logging.ERROR):
        assert await _check(engine) == CLEAN | {"reservation_mismatch": 1}
    (record,) = [r for r in caplog.records if r.message == "billing.ledger_finding"]
    assert record.__dict__["examples"] == [f"{reservation_id} settled 100 {spent or 0}"]


async def test_kapanmamis_rezervin_krediden_dustugu_bulunur(engine: AsyncEngine) -> None:
    reservation_id = await _settled(engine, granted=1_000, actual=100, spent=100)
    async with engine.begin() as connection:
        await connection.execute(
            update(credit_reservations)
            .where(credit_reservations.c.id == reservation_id)
            .values(status="expired", actual_millicredits=None, uncovered_millicredits=None)
        )
    assert await _check(engine) == CLEAN | {"reservation_mismatch": 1}


@pytest.mark.parametrize(("hours", "found"), [(1, 0), (3, 1)])
async def test_sonucu_hic_gelmeyen_is_bulunur(engine: AsyncEngine, hours: int, found: int) -> None:
    ref_id = await _reserve(engine)
    async with engine.begin() as connection:
        await connection.execute(
            update(spendings)
            .where(spendings.c.ref_id == ref_id)
            .values(expires_at=datetime.now(UTC) - timedelta(hours=hours))
        )
    assert await _check(engine) == CLEAN | {"missing_result": found}


async def _change_counter(engine: AsyncEngine, day: date, **values: int) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(daily_spending).where(daily_spending.c.day == day).values(**values)
        )


@pytest.mark.parametrize("column", [c.name for c in daily_spending.columns if c.name != "day"])
async def test_kayan_sayac_bulunur(engine: AsyncEngine, column: str) -> None:
    await _reserve(engine)
    await _change_counter(engine, spending_day(datetime.now(UTC)), **{column: 1})
    assert await _check(engine) == CLEAN | {"counter_drift": 1}


async def test_bir_tarafta_hic_olmayan_gun_bulunur_eski_gun_bulunmaz(engine: AsyncEngine) -> None:
    today = spending_day(datetime.now(UTC))
    async with engine.begin() as connection:
        await connection.execute(
            insert(daily_spending),
            [
                # İşleri silinmeye başlayan gün. Sayaç orada tek başına kalır.
                {"day": today - timedelta(days=7), "total_spent_cost": 5},
                {"day": today - timedelta(days=6), "total_spent_cost": 5},
                # Bütün işleri iptal edilmiş ya da hiç iş olmayan gün.
                {"day": today - timedelta(days=5), "total_spent_cost": 0},
            ],
        )
    assert await _check(engine) == CLEAN | {"counter_drift": 1}

    await _reserve(engine)
    async with engine.begin() as connection:
        await connection.execute(text("DELETE FROM tbl_daily_spending"))
    assert await _check(engine) == CLEAN | {"counter_drift": 1}
