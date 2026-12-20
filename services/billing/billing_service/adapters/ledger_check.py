"""Defter kontrolü: kaybolan ya da yarım kalan bir olayı saatte bir arar.

Yalnızca okur, hiçbir şeyi düzeltmez. Bulguların ne demek olduğu ve elle nasıl kapatılacağı
services/billing/README.md'de.
"""

import logging
from collections.abc import Mapping
from datetime import timedelta
from typing import Any

from codit_platform.gauges import LatestGauge
from sqlalchemy import ColumnElement, Select, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.credit_ledger import REMAINING
from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    credit_transactions,
    daily_spending,
    spendings,
)
from billing_service.domain.daily_spending import SPENDING_TIMEZONE

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 60 * 60.0
TURN_SECONDS = 120.0
# Worker uzun süre kapalı kaldıysa önce bekleyen olaylar işlensin ve süresi dolan rezervler
# kapansın. Yoksa kendiliğinden düzelecek şeyler bulgu sayılırdı.
FIRST_TURN_AFTER_SECONDS = 15 * 60.0
# chat bir olayı en çok 1 saat bekletir, rezerv de 15 dakikada dolar.
RESULT_LATE_AFTER = timedelta(hours=2)
# Daha eski günlerin işleri silinmeye başlar, toplamları eksik çıkardı.
DAYS_BEFORE_TODAY = 6
# Bir bulgunun log'una en çok bu kadar kimlik yazılır. Sayının tamamı ölçümde durur.
LOGGED = 20

_findings = LatestGauge(
    "codit.billing.ledger_findings",
    unit="{finding}",
    description="Son defter kontrolünün bulduğu kayıt sayısı.",
    # Kontrol iki kez üst üste yapılamazsa eski sonuç "sorun yok" gibi görünmesin.
    max_age=2 * INTERVAL_SECONDS + TURN_SECONDS,
)


async def check_ledger(engine: AsyncEngine, *, findings: LatestGauge = _findings) -> None:
    async with engine.connect() as connection:
        # Bütün sorgular aynı anın verisini görür. O sırada biten bir iş sahte fark göstermez.
        await connection.execution_options(
            isolation_level="REPEATABLE READ", postgresql_readonly=True
        )
        await connection.execute(text("SET LOCAL statement_timeout = '60s'"))
        found = {
            check: (await connection.execute(query)).all() for check, query in _checks().items()
        }
    for check, rows in found.items():
        findings.set(len(rows), {"check": check})
        if rows:
            examples = [" ".join(str(value) for value in row) for row in rows[:LOGGED]]
            logger.error(
                "billing.ledger_finding",
                extra={"check": check, "count": len(rows), "examples": examples},
            )


def _checks() -> Mapping[str, Select[Any]]:
    return {
        "negative_grant": select(credit_grants.c.id, REMAINING).where(REMAINING < 0),
        "reservation_mismatch": _reservation_mismatch(),
        "missing_result": select(spendings.c.source, spendings.c.ref_id, spendings.c.estimated_cost)
        .where(
            spendings.c.status == "open", spendings.c.expires_at < func.now() - RESULT_LATE_AFTER
        )
        .order_by(spendings.c.expires_at),
        "counter_drift": _counter_drift(),
    }


def _reservation_mismatch() -> Select[Any]:
    """Krediden düşen toplam, rezervde yazan tutardan farklı. Hiç düşüş yoksa toplam 0'dır."""
    spent = (
        select(
            credit_transactions.c.reservation_id,
            (-func.sum(credit_transactions.c.amount_millicredits)).label("total"),
        )
        .where(credit_transactions.c.type == "spend")
        .group_by(credit_transactions.c.reservation_id)
        .subquery()
    )
    reservation = credit_reservations.c
    expected = func.coalesce(reservation.actual_millicredits, 0)
    actual = func.coalesce(spent.c.total, 0)
    return (
        select(reservation.id, reservation.status, expected, actual)
        .outerjoin(spent, spent.c.reservation_id == reservation.id)
        .where(expected != actual)
    )


def _counter_drift() -> Select[Any]:
    """Günün sayacı işlerin toplamından farklı. Bir tarafta hiç olmayan gün 0 sayılır."""
    job, day = spendings.c, daily_spending.c
    first_day = func.date(func.timezone(SPENDING_TIMEZONE.key, func.now())) - DAYS_BEFORE_TODAY

    def total(amount: ColumnElement[int], status: str, *only: ColumnElement[bool]) -> Any:
        return func.coalesce(func.sum(amount).filter(job.status == status, *only), 0)

    is_guest = job.trial_session_id.is_not(None)
    sums = (
        select(
            job.day,
            total(job.counted_cost, "reported").label("total_spent_cost"),
            total(job.estimated_cost, "open").label("total_reserved_cost"),
            total(job.counted_cost, "reported", job.is_free).label("free_spent_cost"),
            total(job.estimated_cost, "open", job.is_free).label("free_reserved_cost"),
            total(job.counted_cost, "reported", is_guest).label("free_guest_spent_cost"),
        )
        .where(job.day >= first_day)
        .group_by(job.day)
        .subquery()
    )
    counters = select(daily_spending).where(day.day >= first_day).subquery()
    names = [column.name for column in daily_spending.columns if column is not day.day]
    differs = [
        func.coalesce(sums.c[name], 0) != func.coalesce(counters.c[name], 0) for name in names
    ]
    return (
        select(func.coalesce(sums.c.day, counters.c.day).label("day"))
        .select_from(sums.outerjoin(counters, sums.c.day == counters.c.day, full=True))
        .where(or_(*differs))
        .order_by("day")
    )
