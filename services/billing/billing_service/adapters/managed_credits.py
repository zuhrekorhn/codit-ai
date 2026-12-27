"""Yöneticinin değiştirdiği kredilerin PostgreSQL'deki hali (ports/managed_credits.py)."""

import uuid
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, insert, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from billing_service.adapters.credit_ledger import read_credits
from billing_service.adapters.credit_rate import check_rate
from billing_service.adapters.tables import (
    audit_logs,
    credit_grants,
    credit_transactions,
    idempotency_keys,
)
from billing_service.adapters.workspace import is_closed, lock_workspace
from billing_service.domain.credit_entry import CreditEntry
from billing_service.domain.credits import (
    GrantNotFoundError,
    GrantNotRevocableError,
    NothingToRevokeError,
    WorkspaceClosedError,
)
from billing_service.domain.manual_credit import (
    Actor,
    ExpiryInPastError,
    IdempotencyKeyReusedError,
    NewCredit,
    RequestKey,
)


class SqlManagedCredits:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def grant(self, actor: Actor, request: RequestKey, credit: NewCredit) -> CreditEntry:
        async with AsyncSession(self._engine) as session, session.begin():
            connection = await session.connection()
            locked_at = await lock_workspace(connection, credit.workspace_id)
            # Tekrar gelen istek, süre o arada dolsa ya da alan kapansa da ilk cevabı alır.
            if earlier := await _earlier_grant(session, actor, request):
                return _granted(earlier)
            if await is_closed(connection, credit.workspace_id):
                raise WorkspaceClosedError
            if credit.expires_at is not None and credit.expires_at <= locked_at:
                raise ExpiryInPastError
            await check_rate(connection, credit.credits_per_usd)
            statement = insert(credit_grants).values(
                workspace_id=credit.workspace_id,
                source="adjustment",
                amount_millicredits=credit.amount_millicredits,
                note=credit.note,
                granted_at=locked_at,
                expires_at=credit.expires_at,
            )
            row = (await session.execute(statement.returning(credit_grants))).one()
            await _save_key(session, actor, request, row.id)
            await _audit(
                session,
                actor,
                "credit.granted",
                credit.workspace_id,
                {
                    "grant_id": str(row.id),
                    "amount_millicredits": row.amount_millicredits,
                    "expires_at": None if row.expires_at is None else row.expires_at.isoformat(),
                },
            )
            return _granted(row)

    async def revoke(self, actor: Actor, grant_id: uuid.UUID, note: str) -> CreditEntry:
        async with AsyncSession(self._engine) as session, session.begin():
            # Verilen kredinin alanı ve kaynağı hiç değişmez, kilitten önce okunabilir.
            query = select(credit_grants).where(credit_grants.c.id == grant_id)
            grant = (await session.execute(query)).one_or_none()
            if grant is None:
                raise GrantNotFoundError
            if grant.source not in ("adjustment", "trial"):
                raise GrantNotRevocableError
            connection = await session.connection()
            locked_at = await lock_workspace(connection, grant.workspace_id)
            if await is_closed(connection, grant.workspace_id):
                raise NothingToRevokeError
            credits_ = await read_credits(connection, grant.workspace_id, locked_at)
            amount = credits_.revocable(grant_id)
            if amount <= 0:
                raise NothingToRevokeError
            statement = insert(credit_transactions).values(
                workspace_id=grant.workspace_id,
                grant_id=grant_id,
                type="revoke",
                amount_millicredits=-amount,
                note=note,
                created_at=locked_at,
            )
            row = (await session.execute(statement.returning(credit_transactions))).one()
            await _audit(
                session,
                actor,
                "credit.revoked",
                grant.workspace_id,
                {"grant_id": str(grant_id), "amount_millicredits": amount},
            )
            return CreditEntry(
                id=row.id,
                type="revoke",
                amount_millicredits=row.amount_millicredits,
                grant_id=grant_id,
                source=grant.source,
                remaining_millicredits=None,
                spent_on=None,
                note=row.note,
                expires_at=None,
                created_at=row.created_at,
            )


async def _earlier_grant(
    session: AsyncSession, actor: Actor, request: RequestKey
) -> Row[Any] | None:
    """Bu anahtarla daha önce verilen kredi. Anahtar başka bir isteğe aitse hata fırlatır."""
    key = idempotency_keys.c
    query = (
        select(credit_grants, key.request_hash)
        .join(idempotency_keys, key.grant_id == credit_grants.c.id)
        .where(key.scope_id == actor.user_id, key.key == request.key)
    )
    row = (await session.execute(query)).one_or_none()
    if row is not None and row.request_hash != request.request_hash:
        raise IdempotencyKeyReusedError
    return row


async def _save_key(
    session: AsyncSession, actor: Actor, request: RequestKey, grant_id: uuid.UUID
) -> None:
    statement = upsert(idempotency_keys).values(
        scope_id=actor.user_id,
        key=request.key,
        request_hash=request.request_hash,
        grant_id=grant_id,
    )
    saved = statement.on_conflict_do_nothing().returning(idempotency_keys.c.key)
    # Kilit alana göre alınır. Aynı anahtar o sırada başka bir alana kredi vermiş olabilir.
    if await session.scalar(saved) is None:
        raise IdempotencyKeyReusedError


async def _audit(
    session: AsyncSession,
    actor: Actor,
    action: str,
    workspace_id: uuid.UUID,
    after: dict[str, Any],
) -> None:
    """Not serbest metindir, kişisel veri taşıyabilir. Bu yüzden kayda yazılmaz."""
    await write_audit_log(
        session,
        audit_logs,
        actor_user_id=actor.user_id,
        actor_roles=actor.roles,
        action=action,
        target_type="workspace",
        target_id=str(workspace_id),
        after=after,
    )


def _granted(row: Row[Any]) -> CreditEntry:
    """Kredi verildiği andaki satır, yani henüz hiç harcanmamış hali."""
    return CreditEntry(
        id=row.id,
        type="grant",
        amount_millicredits=row.amount_millicredits,
        grant_id=row.id,
        source=row.source,
        remaining_millicredits=row.amount_millicredits,
        spent_on=None,
        note=row.note,
        expires_at=row.expires_at,
        created_at=row.granted_at,
    )
