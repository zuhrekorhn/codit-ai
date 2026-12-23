"""Biten işlerin PostgreSQL'deki kaydı (ports/settlements.py)."""

import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Row, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from billing_service.adapters.credit_ledger import read_credits
from billing_service.adapters.daily_spending import change_day
from billing_service.adapters.reservations import leave_trace
from billing_service.adapters.tables import credit_reservations, credit_transactions, spendings
from billing_service.adapters.workspace import lock_workspace
from billing_service.domain.credits import to_millicredits
from billing_service.domain.daily_spending import SpendingChange, spending_day
from billing_service.domain.job_result import JobResult, SiteCost
from billing_service.domain.reservation import ReservationSource

logger = logging.getLogger(__name__)


class SqlSettlements:
    """Çağıranın session'ıyla yazar, commit etmez."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(self, result: JobResult) -> bool:
        connection = await self._session.connection()
        spending, reservation = await _load(connection, result)
        if spending is None and reservation is None:
            return False
        # Kilit kaydın sahibine göre alınır. Sahibi yalnızca iptal izinde boştur, o zaman olay
        # söyler. Sahip bir daha değişmediği için kilitten önce okunabilir.
        workspace_id = _workspace_of(spending, reservation, result)
        if workspace_id is None:
            moment = (await connection.execute(select(func.clock_timestamp()))).scalar_one()
        else:
            moment = await lock_workspace(connection, workspace_id)
        # Durum, kilit beklenirken değişmiş olabilir.
        spending, reservation = await _load(connection, result, lock=True)
        counted = None
        if spending is not None and spending.status != "reported":
            counted = await _report(connection, spending, result)
        if reservation is not None:
            if result.is_completed and reservation.status in ("open", "expired"):
                await _settle(connection, reservation, result, moment)
            elif not result.is_completed and reservation.status == "open":
                await _close(connection, reservation.id, moment, status="cancelled")
        if counted is not None:
            await change_day(connection, counted)
        return True

    async def add_site_cost(self, cost: SiteCost) -> None:
        connection = await self._session.connection()
        day = spending_day(cost.occurred_at)
        # Satır, defter kontrolü sayacı işlerin toplamıyla karşılaştırdığı için yazılır.
        statement = upsert(spendings).values(
            source="model",
            ref_id=cost.ref_id,
            day=day,
            is_free=False,
            estimated_cost=0,
            reported_cost=cost.cost,
            counted_cost=cost.cost,
            status="reported",
            expires_at=cost.occurred_at,
            occurred_at=cost.occurred_at,
        )
        saved = statement.on_conflict_do_nothing().returning(spendings.c.ref_id)
        if await connection.scalar(saved) is not None:
            await change_day(
                connection, SpendingChange(day, is_free=False, is_guest=False, spent=cost.cost)
            )

    async def leave_trace(self, source: ReservationSource, ref_id: uuid.UUID) -> bool:
        # Olayla aynı transaction'da yazılır: olay işlenemezse iz de kalmaz.
        return await leave_trace(await self._session.connection(), source, ref_id)


async def _load(
    connection: AsyncConnection, result: JobResult, *, lock: bool = False
) -> tuple[Row[Any] | None, Row[Any] | None]:
    rows = []
    for table in (spendings, credit_reservations):
        query = select(table).where(
            table.c.source == result.source, table.c.ref_id == result.ref_id
        )
        if lock:
            query = query.with_for_update()
        rows.append((await connection.execute(query)).one_or_none())
    return rows[0], rows[1]


def _workspace_of(
    spending: Row[Any] | None, reservation: Row[Any] | None, result: JobResult
) -> uuid.UUID | None:
    if reservation is not None:
        owner: uuid.UUID = reservation.workspace_id
        return owner
    if spending is None or _is_trace(spending):
        return result.workspace_id
    member: uuid.UUID | None = spending.workspace_id
    return member


def _is_trace(spending: Row[Any]) -> bool:
    """İptal rezervden önce geldiyse satırda işin sahibi yazmaz."""
    return spending.workspace_id is None and spending.trial_session_id is None


async def _report(
    connection: AsyncConnection, spending: Row[Any], result: JobResult
) -> SpendingChange:
    """Bildirilen tutarı kayda yazar, günün sayacına yapılacak değişikliği döner."""
    values: dict[str, Any] = {
        "status": "reported",
        "reported_cost": result.reported_cost,
        "occurred_at": result.occurred_at,
        "counted_cost": result.counted_cost(
            spending.estimated_cost, was_cancelled=spending.status == "cancelled"
        ),
    }
    if spending.kind is None and result.kind is not None:
        # İptal izinde tür yazmaz, medya satırı raporlanınca tür gerekir (CHECK).
        values["kind"] = result.kind
    if _is_trace(spending):
        values |= {
            "workspace_id": result.workspace_id,
            "trial_session_id": result.trial_session_id,
            "is_free": result.trial_session_id is not None,
        }
    reported = (
        await connection.execute(
            update(spendings)
            .where(spendings.c.source == result.source, spendings.c.ref_id == result.ref_id)
            .values(values)
            .returning(spendings)
        )
    ).one()
    return SpendingChange(
        reported.day,
        is_free=reported.is_free,
        is_guest=reported.trial_session_id is not None,
        # İptal edilen işin yeri iptalde geri verildi.
        reserved=-spending.estimated_cost if spending.status == "open" else 0,
        spent=reported.counted_cost,
    )


async def _settle(
    connection: AsyncConnection, reservation: Row[Any], result: JobResult, moment: datetime
) -> None:
    credits_ = await read_credits(
        connection,
        reservation.workspace_id,
        moment,
        valid_since=min(reservation.created_at, moment),
        without=reservation.id,
    )
    settlement = credits_.settle(
        to_millicredits(result.cost), is_free=reservation.is_free, as_of=moment
    )
    if settlement.spent:
        await connection.execute(
            insert(credit_transactions),
            [
                {
                    "workspace_id": reservation.workspace_id,
                    "grant_id": grant_id,
                    "type": "spend",
                    "amount_millicredits": -amount,
                    "reservation_id": reservation.id,
                    "created_at": moment,
                }
                for grant_id, amount in settlement.spent
            ],
        )
    if settlement.uncovered:
        # Arada bir olması olağan. Sıklaşırsa tahmin düşük kalıyor ya da olaylar gecikiyordur.
        logger.warning(
            "billing.uncovered",
            extra={"millicredits": settlement.uncovered, "reservation": reservation.status},
        )
    await _close(
        connection,
        reservation.id,
        moment,
        status="settled",
        actual_millicredits=settlement.total,
        uncovered_millicredits=settlement.uncovered,
    )


async def _close(
    connection: AsyncConnection, reservation_id: uuid.UUID, moment: datetime, **values: Any
) -> None:
    await connection.execute(
        update(credit_reservations)
        .where(credit_reservations.c.id == reservation_id)
        .values(closed_at=moment, **values)
    )
