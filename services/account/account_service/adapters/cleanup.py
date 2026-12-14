"""account'un temizlik adımları: saklama süresi dolan silinmiş hesaplar ve gönderilmiş olaylar.

Süreler docs/DATA_RETENTION.md'de.
"""

from collections.abc import Mapping

from codit_platform.cleanup import DeleteBatch, sent_events
from codit_platform.deleted_accounts import DELETED_ACCOUNTS_KEPT_FOR
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from account_service.adapters.tables import (
    consents,
    outbox,
    users,
    workspace_members,
    workspaces,
)

ACCOUNT_BATCH = 100


def cleanup_steps(engine: AsyncEngine) -> Mapping[str, DeleteBatch]:
    return {
        "tbl_users": _old_accounts(engine),
        "tbl_outbox": sent_events(engine, outbox),
    }


def _old_accounts(engine: AsyncEngine) -> DeleteBatch:
    """Hesabın satırını, kişisel alanını, üyeliğini ve onay geçmişini birlikte siler."""
    # Kimliği henüz silinmemiş hesap kalır. Keycloak'taki kaydı bulmanın tek yolu bu satırdır.
    old = (
        select(users.c.id)
        .where(
            users.c.deleted_at < func.now() - DELETED_ACCOUNTS_KEPT_FOR,
            users.c.identity_erased_at.is_not(None),
        )
        .order_by(users.c.deleted_at)
        .limit(ACCOUNT_BATCH)
    )

    async def delete_batch() -> int:
        async with engine.begin() as connection:
            user_ids = (await connection.execute(old)).scalars().all()
            if not user_ids:
                return 0
            # Diğer satırlar kullanıcıya bağlı olduğu için kullanıcı en son silinir.
            for table, owner in (
                (consents, consents.c.user_id),
                (workspace_members, workspace_members.c.user_id),
                (workspaces, workspaces.c.created_by),
                (users, users.c.id),
            ):
                await connection.execute(delete(table).where(owner.in_(user_ids)))
            return len(user_ids)

    return delete_batch
