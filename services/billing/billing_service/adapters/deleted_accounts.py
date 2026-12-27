"""Silinen hesapların PostgreSQL'deki kaydı (ports/deleted_accounts.py)."""

from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from billing_service.adapters.tables import (
    credit_grants,
    credit_transactions,
    deleted_accounts,
    welcome_skips,
)
from billing_service.adapters.workspace import lock_workspace
from billing_service.domain.deleted_account import DeletedAccount


class SqlDeletedAccounts:
    """Çağıranın session'ıyla yazar, commit etmez."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def close(self, account: DeletedAccount) -> None:
        # Sıra her zaman aynı olmalı. Yoksa iki transaction birbirinin kilidini bekleyebilir.
        workspace_ids = sorted(set(account.workspace_ids))
        if not workspace_ids:
            return
        connection = await self._session.connection()
        for workspace_id in workspace_ids:
            await lock_workspace(connection, workspace_id)
        rows = [{"workspace_id": id_, "user_id": account.user_id} for id_ in workspace_ids]
        await connection.execute(insert(deleted_accounts).values(rows).on_conflict_do_nothing())
        # Kapalı alana kredi zaten yazılmaz, bu kayda artık gerek yok.
        await connection.execute(
            delete(welcome_skips).where(welcome_skips.c.workspace_id.in_(workspace_ids))
        )
        for table in (credit_grants, credit_transactions):
            # Notu boş satır da güncellenseydi defterin tetikleyicisi bütün işlemi reddederdi.
            await connection.execute(
                update(table)
                .where(table.c.workspace_id.in_(workspace_ids), table.c.note.is_not(None))
                .values(note=None)
            )
