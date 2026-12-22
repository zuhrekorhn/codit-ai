"""Kredi defterinin PostgreSQL'deki hali (ports/credit_ledger.py)."""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Select,
    Text,
    cast,
    exists,
    func,
    literal,
    null,
    or_,
    select,
    tuple_,
    union_all,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    credit_transactions,
)
from billing_service.adapters.workspace import is_closed, lock_workspace
from billing_service.domain.credit_entry import CreditEntry, EntryFilter, ListPosition
from billing_service.domain.credits import (
    WELCOME_MILLICREDITS,
    Credits,
    Grant,
    Hold,
    WorkspaceClosedError,
)

_grants, _reservations, _transactions = (
    credit_grants.c,
    credit_reservations.c,
    credit_transactions.c,
)
# Tahsisin kalanı saklanmaz, her seferinde hareketlerinden toplanır.
REMAINING: ColumnElement[int] = _grants.amount_millicredits + func.coalesce(
    select(func.sum(_transactions.amount_millicredits))
    .where(_transactions.grant_id == _grants.id)
    .scalar_subquery(),
    0,
)


async def read_credits(
    connection: AsyncConnection,
    workspace_id: uuid.UUID,
    as_of: datetime | None = None,
    *,
    valid_since: datetime | None = None,
    without: uuid.UUID | None = None,
) -> Credits:
    """as_of anında geçerli krediler ve rezervler. Verilmezse şu an.

    valid_since verilirse o zamandan sonra süresi dolan krediler de döner. without, hesaba
    katılmayacak rezervin kimliğidir.

    İkisi tek sorguda okunur. Ayrı okunsalardı araya bir kesinleşme girebilir, aynı cevap hem
    rezerv hem harcama sayılırdı.
    """
    moment = func.now() if as_of is None else literal(as_of)
    grants_until = moment if valid_since is None else literal(valid_since)
    grants = select(
        _grants.id,
        _grants.source,
        REMAINING.label("amount"),
        _grants.granted_at,
        _grants.expires_at,
        null().label("is_free"),
    ).where(
        _grants.workspace_id == workspace_id,
        or_(_grants.expires_at.is_(None), _grants.expires_at > grants_until),
    )
    holds = select(
        _reservations.id,
        null(),
        _reservations.estimated_millicredits,
        _reservations.created_at,
        _reservations.expires_at,
        _reservations.is_free,
    ).where(
        _reservations.workspace_id == workspace_id,
        _reservations.status == "open",
        _reservations.expires_at > moment,
    )
    if without is not None:
        holds = holds.where(_reservations.id != without)
    rows = (await connection.execute(union_all(grants, holds))).all()
    return Credits(
        grants=tuple(
            # SUM bigint sütunda numeric döner.
            Grant(row.id, row.source, int(row.amount), row.granted_at, row.expires_at)
            for row in rows
            if row.source is not None
        ),
        holds=tuple(
            Hold(row.id, row.is_free, int(row.amount)) for row in rows if row.source is None
        ),
    )


async def write_welcome(
    connection: AsyncConnection, workspace_id: uuid.UUID, granted_at: datetime
) -> None:
    """Hoş geldin kredisi yoksa yazar. Çağıran önce alanın kilidini almış olmalıdır."""
    await connection.execute(
        insert(credit_grants)
        .values(
            workspace_id=workspace_id,
            source="trial",
            source_ref=workspace_id,
            amount_millicredits=WELCOME_MILLICREDITS,
            granted_at=granted_at,
        )
        .on_conflict_do_nothing(index_elements=["source", "source_ref"])
    )


class SqlCreditLedger:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def credits(self, workspace_id: uuid.UUID) -> Credits:
        async with self._engine.connect() as connection:
            return await read_credits(connection, workspace_id)

    async def ensure_welcome(self, workspace_id: uuid.UUID) -> None:
        welcome = exists().where(_grants.source == "trial", _grants.source_ref == workspace_id)
        # Kredi bir kez yazılır, bakiye ise sık okunur. Kilit yalnızca yazılacaksa alınır.
        async with self._engine.connect() as connection:
            if await is_closed(connection, workspace_id):
                raise WorkspaceClosedError
            if await connection.scalar(select(welcome)):
                return
        async with self._engine.begin() as connection:
            locked_at = await lock_workspace(connection, workspace_id)
            # Hesap, kilit beklenirken silinmiş olabilir.
            if await is_closed(connection, workspace_id):
                raise WorkspaceClosedError
            await write_welcome(connection, workspace_id, locked_at)

    async def entries(
        self,
        workspace_id: uuid.UUID,
        wanted: EntryFilter,
        *,
        after: ListPosition | None,
        limit: int,
    ) -> Sequence[CreditEntry]:
        rows = union_all(_grant_entries(workspace_id), _spent_entries(workspace_id)).subquery()
        order = (rows.c.created_at, rows.c.id)
        query = select(rows).order_by(*(column.desc() for column in order)).limit(limit)
        if after is not None:
            query = query.where(tuple_(*order) < (after.created_at, after.id))
        if wanted.types:
            query = query.where(rows.c.type.in_(wanted.types))
        if wanted.since is not None:
            query = query.where(rows.c.created_at >= wanted.since)
        if wanted.until is not None:
            query = query.where(rows.c.created_at < wanted.until)
        async with self._engine.connect() as connection:
            found = (await connection.execute(query)).mappings().all()
        return [_entry(dict(row)) for row in found]


def _grant_entries(workspace_id: uuid.UUID) -> Select[*tuple[Any, ...]]:
    return select(
        _grants.id,
        literal("grant").label("type"),
        _grants.amount_millicredits,
        _grants.id.label("grant_id"),
        _grants.source,
        REMAINING.label("remaining_millicredits"),
        cast(null(), Text).label("spent_on"),
        _grants.note,
        _grants.expires_at,
        _grants.granted_at.label("created_at"),
    ).where(_grants.workspace_id == workspace_id)


def _spent_entries(workspace_id: uuid.UUID) -> Select[*tuple[Any, ...]]:
    return (
        select(
            _transactions.id,
            _transactions.type,
            _transactions.amount_millicredits,
            _transactions.grant_id,
            _grants.source,
            null(),
            _reservations.source,
            _transactions.note,
            null(),
            _transactions.created_at,
        )
        .join(credit_grants, _grants.id == _transactions.grant_id)
        .outerjoin(credit_reservations, _reservations.id == _transactions.reservation_id)
        .where(_transactions.workspace_id == workspace_id)
    )


def _entry(row: dict[str, Any]) -> CreditEntry:
    remaining = row.pop("remaining_millicredits")
    return CreditEntry(**row, remaining_millicredits=None if remaining is None else int(remaining))
