"""Rezervlerin PostgreSQL'deki hali (ports/reservations.py)."""

import uuid
from datetime import datetime

from codit_platform.http_client import ServiceUnavailableError
from sqlalchemy import and_, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from billing_service.adapters.credit_ledger import read_credits
from billing_service.adapters.daily_spending import (
    change_day,
    count_open,
    hold,
    read_limits,
    workspace_usage,
)
from billing_service.adapters.tables import credit_reservations, spendings
from billing_service.adapters.welcome_credit import welcome
from billing_service.adapters.workspace import is_closed, lock_workspace, short_transaction
from billing_service.domain.credits import (
    MILLICREDIT_COST,
    WorkspaceClosedError,
    to_millicredits,
)
from billing_service.domain.daily_spending import (
    FreeAllowance,
    SpendingChange,
    SpendingRefusedError,
    WorkspaceShare,
    check_open_answers,
    spending_day,
)
from billing_service.domain.reservation import (
    InsufficientCreditError,
    Reservation,
    ReservationCancelledError,
    ReservationConflictError,
    ReservationRequest,
    ReservationSource,
)


class SqlReservations:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def open(self, request: ReservationRequest) -> Reservation:
        async with short_transaction(self._engine) as connection:
            if request.workspace_id is None:
                return await _open_for_guest(connection, request)
            answer = await _open_for_member(connection, request, request.workspace_id)
        if isinstance(answer, Reservation):
            return answer
        raise answer

    async def cancel(self, source: ReservationSource, ref_id: uuid.UUID) -> None:
        async with short_transaction(self._engine) as connection:
            if await leave_trace(connection, source, ref_id):
                return
            # Kayıt var, ama sahibi ve durumu ancak okununca bilinir. Sahibi bir daha değişmez,
            # bu yüzden kilitten önce okunabilir.
            this = (spendings.c.source == source, spendings.c.ref_id == ref_id)
            workspace_id = await connection.scalar(select(spendings.c.workspace_id).where(*this))
            if workspace_id is not None:
                await lock_workspace(connection, workspace_id)
            cancelled = (
                update(spendings)
                .where(*this, spendings.c.status == "open")
                .values(status="cancelled", counted_cost=0)
                .returning(
                    spendings.c.day,
                    spendings.c.is_free,
                    spendings.c.trial_session_id,
                    spendings.c.estimated_cost,
                )
            )
            freed = (await connection.execute(cancelled)).one_or_none()
            await connection.execute(
                update(credit_reservations)
                .where(
                    credit_reservations.c.source == source,
                    credit_reservations.c.ref_id == ref_id,
                    credit_reservations.c.status == "open",
                )
                .values(status="cancelled", closed_at=func.clock_timestamp())
            )
            if freed is not None:
                await change_day(
                    connection,
                    SpendingChange(
                        freed.day,
                        is_free=freed.is_free,
                        is_guest=freed.trial_session_id is not None,
                        reserved=-freed.estimated_cost,
                    ),
                )


async def leave_trace(
    connection: AsyncConnection, source: ReservationSource, ref_id: uuid.UUID
) -> bool:
    """Kayıt yoksa iptal izi yazar. Varsa dokunmaz ve False döner."""
    moment = (await connection.execute(select(func.clock_timestamp()))).scalar_one()
    statement = insert(spendings).values(
        source=source,
        ref_id=ref_id,
        day=spending_day(moment),
        is_free=False,
        estimated_cost=0,
        counted_cost=0,
        status="cancelled",
        created_at=moment,
        expires_at=moment,
    )
    saved = statement.on_conflict_do_nothing().returning(spendings.c.ref_id)
    return await connection.scalar(saved) is not None


async def _open_for_guest(connection: AsyncConnection, request: ReservationRequest) -> Reservation:
    opened_at = (await connection.execute(select(func.clock_timestamp()))).scalar_one()
    if not await _add_spending(connection, request, opened_at, is_free=True):
        return await _existing_after_race(connection, request)
    change = SpendingChange(
        spending_day(opened_at), is_free=True, is_guest=True, reserved=request.estimated_cost
    )
    await hold(connection, change, opened_at, allowance=None)
    return Reservation(None, request.expires_at(opened_at))


async def _open_for_member(
    connection: AsyncConnection, request: ReservationRequest, workspace_id: uuid.UUID
) -> Reservation | InsufficientCreditError | SpendingRefusedError:
    """Yer yoksa nedenini fırlatmaz, döner. Fırlatsaydı hoş geldin kararı da geri alınırdı.

    Karar kaybolsaydı kredi kapalıyken gelen üye, ayar açılınca kredi alırdı.
    """
    opened_at = await lock_workspace(connection, workspace_id)
    # Önce buna bakılır. Yoksa cevabı yolda kaybolan istek, kendi ayırdığı krediye takılırdı.
    if (found := await _existing(connection, request)) is not None:
        return found
    if await is_closed(connection, workspace_id):
        raise WorkspaceClosedError
    await welcome(connection, workspace_id, opened_at)
    try:
        async with connection.begin_nested():
            return await _reserve(connection, request, workspace_id, opened_at)
    except (InsufficientCreditError, SpendingRefusedError) as refused:
        return refused


async def _reserve(
    connection: AsyncConnection,
    request: ReservationRequest,
    workspace_id: uuid.UUID,
    opened_at: datetime,
) -> Reservation:
    limits = await read_limits(connection)
    check_open_answers(await count_open(connection, workspace_id, opened_at), limits)
    credits_ = await read_credits(connection, workspace_id, opened_at)
    day, cost = spending_day(opened_at), request.estimated_cost
    usage, free_usage = await workspace_usage(connection, workspace_id, day, opened_at)
    share = None
    available = credits_.available * MILLICREDIT_COST
    available_paid = credits_.available_paid * MILLICREDIT_COST
    if limits.workspace_share is not None:
        share = WorkspaceShare(usage, limits.workspace_share)
        # Daha kısa cevap önerilirken paya sığmayacak bir tutar söylenmesin.
        available, available_paid = min(available, share.room), min(available_paid, share.room)
    allowance = FreeAllowance(
        free_usage,
        limit=limits.free_workspace,
        available=available,
        available_paid=available_paid,
    )
    needed = to_millicredits(cost)
    if needed > credits_.available:
        raise InsufficientCreditError(available_cost=allowance.affordable, required_cost=cost)
    if share is not None:
        share.check(cost, opened_at, available_cost=allowance.affordable)
    is_free = needed > credits_.available_paid
    if is_free:
        allowance.check(cost, opened_at)
    if not await _add_spending(connection, request, opened_at, is_free=is_free):
        return await _existing_after_race(connection, request)
    expires_at = request.expires_at(opened_at)
    statement = insert(credit_reservations).values(
        workspace_id=workspace_id,
        source=request.source,
        ref_id=request.ref_id,
        is_free=is_free,
        estimated_millicredits=needed,
        status="open",
        created_at=opened_at,
        expires_at=expires_at,
    )
    saved = statement.on_conflict_do_nothing(index_elements=["source", "ref_id"])
    id_ = await connection.scalar(saved.returning(credit_reservations.c.id))
    if id_ is None:
        # tbl_spendings satırı 7 gün sonra silinir, rezerv kalır. Çok eski bir kimlik gelmiş.
        raise ReservationConflictError
    change = SpendingChange(day, is_free=is_free, is_guest=False, reserved=cost)
    await hold(connection, change, opened_at, allowance=allowance if is_free else None)
    return Reservation(id_, expires_at)


async def _add_spending(
    connection: AsyncConnection,
    request: ReservationRequest,
    opened_at: datetime,
    *,
    is_free: bool,
) -> bool:
    """Aynı kimlikle bir kayıt varsa False döner. O kaydı yazan sürüyorsa bitmesini bekler."""
    statement = insert(spendings).values(
        source=request.source,
        ref_id=request.ref_id,
        workspace_id=request.workspace_id,
        trial_session_id=request.trial_session_id,
        kind=request.kind,
        max_duration_seconds=request.max_duration_seconds,
        day=spending_day(opened_at),
        is_free=is_free,
        estimated_cost=request.estimated_cost,
        counted_cost=request.estimated_cost,
        status="open",
        created_at=opened_at,
        expires_at=request.expires_at(opened_at),
    )
    saved = statement.on_conflict_do_nothing().returning(spendings.c.ref_id)
    return await connection.scalar(saved) is not None


async def _existing(connection: AsyncConnection, request: ReservationRequest) -> Reservation | None:
    """Aynı kimlikle daha önce ayrılan yer. Kapanmış olsa da döner."""
    spending, reservation = spendings.c, credit_reservations.c
    same_job = and_(reservation.source == spending.source, reservation.ref_id == spending.ref_id)
    query = (
        select(
            spendings,
            reservation.id.label("reservation_id"),
            reservation.status.label("reservation_status"),
        )
        .outerjoin(credit_reservations, same_job)
        .where(spending.source == request.source, spending.ref_id == request.ref_id)
    )
    row = (await connection.execute(query)).one_or_none()
    if row is None:
        return None
    # İptal edilen işe harcama yine de gelebilir, o zaman satırın durumu reported olur. İptal,
    # rezervin durumundan ya da hiç yazılmamış süre sınırından anlaşılır.
    if "cancelled" in (row.status, row.reservation_status) or row.max_duration_seconds is None:
        raise ReservationCancelledError
    earlier = ReservationRequest(
        source=row.source,
        ref_id=row.ref_id,
        workspace_id=row.workspace_id,
        trial_session_id=row.trial_session_id,
        kind=row.kind,
        estimated_cost=row.estimated_cost,
        max_duration_seconds=row.max_duration_seconds,
    )
    if earlier != request:
        raise ReservationConflictError
    return Reservation(row.reservation_id, row.expires_at)


async def _existing_after_race(
    connection: AsyncConnection, request: ReservationRequest
) -> Reservation:
    """Aynı kimliği o sırada başka bir istek yazdı. Yazdığını görmek için yeniden okunur."""
    found = await _existing(connection, request)
    if found is None:
        raise ServiceUnavailableError("reservation")
    return found
