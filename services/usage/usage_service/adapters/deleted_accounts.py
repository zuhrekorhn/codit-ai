"""Kayıtların PostgreSQL'de isimsizleşmesi (ports/deleted_accounts.py'nin gerçek hali)."""

from sqlalchemy import delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from usage_service.adapters.tables import deleted_accounts, usage_daily, usage_records
from usage_service.adapters.usage_records import DAY_TOTALS, add_to_existing_day
from usage_service.domain.deleted_account import DELETED_ACCOUNT_ID, DeletedAccount


class SqlDeletedAccounts:
    """Çağıranın session'ıyla yazar, commit etmez."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, account: DeletedAccount) -> None:
        for workspace_id in account.workspace_ids:
            await self._session.execute(
                insert(deleted_accounts)
                .values(workspace_id=workspace_id, user_id=account.user_id)
                .on_conflict_do_nothing()
            )

    async def anonymize(self, account: DeletedAccount) -> None:
        await self._session.execute(
            update(usage_records)
            .where(
                usage_records.c.user_id == account.user_id,
                usage_records.c.workspace_id.in_(account.workspace_ids),
            )
            .values(user_id=DELETED_ACCOUNT_ID, workspace_id=DELETED_ACCOUNT_ID)
        )
        await self._merge_days(account)

    async def _merge_days(self, account: DeletedAccount) -> None:
        """Alanların özet satırlarını siler ve sayılarını silinmiş hesapların satırına ekler."""
        # Silme ve ekleme tek sorgudur: eklenen sayılar, silinen satırların o anki sayılarıdır.
        moved = (
            delete(usage_daily)
            .where(usage_daily.c.workspace_id.in_(account.workspace_ids))
            .returning(usage_daily)
            .cte("moved")
        )
        day = (moved.c.usage_date, moved.c.model_id)
        totals = (
            select(
                func.gen_random_uuid(),
                literal(DELETED_ACCOUNT_ID),
                *day,
                *(func.sum(moved.c[name]) for name in DAY_TOTALS),
            )
            .group_by(*day)
            # Aynı anda silinen iki hesap ortak satırları aynı sırada kilitlesin.
            .order_by(*day)
        )
        columns = ["id", "workspace_id", "usage_date", "model_id", *DAY_TOTALS]
        await self._session.execute(
            add_to_existing_day(insert(usage_daily).from_select(columns, totals))
        )
