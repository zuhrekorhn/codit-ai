"""usage'ın temizlik adımları: silmeden sonra gelen kayıtlar, eski olay kayıtları ve saklama
süresi dolan silinmiş hesaplar. Süreler docs/DATA_RETENTION.md'de.
"""

from collections.abc import Mapping

from codit_platform.cleanup import DeleteBatch
from codit_platform.cleanup import processed_events as old_processed_events
from codit_platform.deleted_accounts import may_get_late_data, old_deleted_accounts
from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from usage_service.adapters.deleted_accounts import SqlDeletedAccounts
from usage_service.adapters.tables import (
    deleted_accounts,
    processed_events,
    usage_daily,
    usage_records,
)
from usage_service.domain.deleted_account import DeletedAccount

# Bir hesabın çok kaydı olabilir, bu yüzden grup küçüktür.
ACCOUNT_BATCH = 20


def cleanup_steps(engine: AsyncEngine) -> Mapping[str, DeleteBatch]:
    return {
        "late_usage": _anonymize_late_usage(engine),
        "tbl_processed_events": old_processed_events(engine, processed_events),
        "tbl_deleted_accounts": old_deleted_accounts(engine, deleted_accounts),
    }


def _anonymize_late_usage(engine: AsyncEngine) -> DeleteBatch:
    """Hesap silindikten sonra gelen kayıtları isimsiz yapar, kaç hesaba dokunduğunu döner."""
    # Yalnızca kimliği duran kaydı olan hesaplar seçilir. İsimsizleşen hesap bir daha
    # seçilmez, bu yüzden adım sonunda 0 döner ve temizlik biter.
    has_late_usage = or_(
        exists().where(
            usage_records.c.workspace_id == deleted_accounts.c.workspace_id,
            usage_records.c.user_id == deleted_accounts.c.user_id,
        ),
        exists().where(usage_daily.c.workspace_id == deleted_accounts.c.workspace_id),
    )
    query = (
        select(deleted_accounts.c.user_id, deleted_accounts.c.workspace_id)
        .where(may_get_late_data(deleted_accounts), has_late_usage)
        .limit(ACCOUNT_BATCH)
    )

    async def anonymize_batch() -> int:
        async with AsyncSession(engine) as session, session.begin():
            rows = (await session.execute(query)).all()
            for row in rows:
                account = DeletedAccount(row.user_id, (row.workspace_id,))
                await SqlDeletedAccounts(session).anonymize(account)
        return len(rows)

    return anonymize_batch
