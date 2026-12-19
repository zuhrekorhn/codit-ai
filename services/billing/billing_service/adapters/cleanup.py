"""billing'in saatlik işi: süresi dolan rezervleri ve kredileri kapatır, eski kayıtları siler.

Bakiye, süresi dolanı bu iş çalışmadan da saymaz. Bu iş yalnızca kaydı tamamlar.
Saklama süreleri services/billing/SCHEMA.md'de.
"""

import uuid
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timedelta

from codit_platform.cleanup import DeleteBatch, delete_old_rows
from codit_platform.cleanup import processed_events as old_processed_events
from sqlalchemy import ColumnElement, Select, exists, func, insert, literal, select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from billing_service.adapters.credit_ledger import REMAINING
from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    credit_transactions,
    deleted_accounts,
    idempotency_keys,
    processed_events,
    spendings,
)
from billing_service.adapters.workspace import lock_workspace, short_transaction

SPENDINGS_KEPT_FOR = timedelta(days=7)
KEYS_KEPT_FOR = timedelta(hours=24)
# Silinen hesabın kredi hareketi bu süreden sonra mesajına numarayla bağlanamaz. Daha geç gelen
# cevap krediden düşmez, tutarı yine usage'da kalır.
DELETED_REFS_KEPT_FOR = timedelta(days=7)
REF_BATCH = 1_000
# Her alan ayrı transaction'dır. Bir grup, temizliğin 30 saniyelik sınırına sığmalı.
WORKSPACE_BATCH = 50

# Alanın kilidi alındıktan sonra, o andaki duruma göre kaç satır kapattığını döner.
CloseExpired = Callable[[AsyncConnection, uuid.UUID, datetime], Awaitable[int]]


def cleanup_steps(engine: AsyncEngine) -> Mapping[str, DeleteBatch]:
    return {
        "tbl_credit_reservations": _close_expired(
            engine,
            select(credit_reservations.c.workspace_id).where(_expired_hold(func.now())),
            _expire_reservations,
        ),
        "tbl_credit_grants": _close_expired(
            engine,
            select(credit_grants.c.workspace_id).where(_expired_grant(func.now())),
            _expire_grants,
        ),
        "tbl_spendings": delete_old_rows(
            engine, spendings, spendings.c.created_at, SPENDINGS_KEPT_FOR
        ),
        "tbl_idempotency_keys": delete_old_rows(
            engine, idempotency_keys, idempotency_keys.c.created_at, KEYS_KEPT_FOR
        ),
        "tbl_credit_reservations.ref_id": _forget_messages(engine),
        # tbl_deleted_accounts burada temizlenmez. Alanın defteri durduğu sürece kapalı kalmalı.
        "tbl_processed_events": old_processed_events(engine, processed_events),
    }


def _close_expired(
    engine: AsyncEngine, workspaces: Select[uuid.UUID], close: CloseExpired
) -> DeleteBatch:
    query = workspaces.distinct().limit(WORKSPACE_BATCH)

    async def close_batch() -> int:
        async with engine.connect() as connection:
            found = (await connection.execute(query)).scalars().all()
        closed = 0
        for workspace_id in found:
            async with short_transaction(engine) as connection:
                locked_at = await lock_workspace(connection, workspace_id)
                closed += await close(connection, workspace_id, locked_at)
        return closed

    return close_batch


def _forget_messages(engine: AsyncEngine) -> DeleteBatch:
    """Silinen hesapların kapanmış rezervlerinden mesaj numarasını kaldırır."""
    closed = select(deleted_accounts.c.workspace_id).where(
        deleted_accounts.c.deleted_at <= func.now() - DELETED_REFS_KEPT_FOR
    )
    batch = (
        select(credit_reservations.c.id)
        .where(
            credit_reservations.c.workspace_id.in_(closed),
            credit_reservations.c.status != "open",
            credit_reservations.c.ref_id.is_not(None),
        )
        .limit(REF_BATCH)
        .with_for_update(skip_locked=True)
    )
    statement = (
        update(credit_reservations).where(credit_reservations.c.id.in_(batch)).values(ref_id=None)
    )

    async def forget_batch() -> int:
        async with engine.begin() as connection:
            return (await connection.execute(statement)).rowcount

    return forget_batch


def _expired_hold(moment: ColumnElement[datetime]) -> ColumnElement[bool]:
    return (credit_reservations.c.status == "open") & (credit_reservations.c.expires_at <= moment)


def _expired_grant(moment: ColumnElement[datetime]) -> ColumnElement[bool]:
    # Cevap, başladığında geçerli olan krediden düşer. Sonucu kuyrukta gecikmiş olabilir. Kredi
    # ondan önce kapatılsaydı cevap kullanıcının başka kredisinden düşerdi. Rezervin durumuna
    # bakmak yetmez, sonuç gelmese de rezervin süresi dolar.
    may_still_spend = exists().where(
        spendings.c.workspace_id == credit_grants.c.workspace_id,
        spendings.c.status == "open",
        spendings.c.created_at < credit_grants.c.expires_at,
    )
    return (credit_grants.c.expires_at <= moment) & (REMAINING > 0) & ~may_still_spend


async def _expire_reservations(
    connection: AsyncConnection, workspace_id: uuid.UUID, moment: datetime
) -> int:
    statement = (
        update(credit_reservations)
        .where(credit_reservations.c.workspace_id == workspace_id, _expired_hold(literal(moment)))
        .values(status="expired", closed_at=moment)
    )
    return (await connection.execute(statement)).rowcount


async def _expire_grants(
    connection: AsyncConnection, workspace_id: uuid.UUID, moment: datetime
) -> int:
    """Kalan kredi kadar düşüş satırı yazar. Verilen kredinin satırı değişmez."""
    expired = select(
        credit_grants.c.workspace_id,
        credit_grants.c.id,
        literal("expire"),
        -REMAINING,
        literal(moment),
    ).where(credit_grants.c.workspace_id == workspace_id, _expired_grant(literal(moment)))
    columns = ["workspace_id", "grant_id", "type", "amount_millicredits", "created_at"]
    statement = insert(credit_transactions).from_select(columns, expired)
    return (await connection.execute(statement)).rowcount
