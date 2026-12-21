"""Silinen hesabın sohbetleri PostgreSQL'de (ports/deleted_accounts.py'nin gerçek hali)."""

import uuid
from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from chat_service.adapters.tables import conversations, deleted_accounts, messages
from chat_service.domain.deleted_account import DeletedAccount
from chat_service.domain.message import OPEN_STATUSES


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

    async def delete_conversations(self, account: DeletedAccount, keep_for: timedelta) -> None:
        await delete_conversations_of(self._session, account.workspace_ids, keep_for)


async def delete_conversations_of(
    session: AsyncSession,
    workspace_ids: Sequence[uuid.UUID] | Select[tuple[uuid.UUID]],
    keep_for: timedelta,
) -> int:
    """Kuralı bu alanların sohbetlerine uygular, kaç sohbetin değiştiğini döner.

    Alanlar liste ya da sorgu olarak verilir. Kural ikinci kez uygulanınca 0 döner.
    """
    purge_after = func.now() + keep_for
    # Sohbet satırları kilitlenir. Aynı anda yazılan mesaj ya bundan önce biter ve cevabı
    # aşağıda bulunur ya da sohbeti silinmiş görüp yazılmaz.
    changed = await session.execute(
        update(conversations)
        .where(
            conversations.c.workspace_id.in_(workspace_ids),
            or_(conversations.c.deleted_at.is_(None), conversations.c.purge_after > purge_after),
        )
        .values(
            deleted_at=func.coalesce(conversations.c.deleted_at, func.now()),
            purge_after=purge_after,
        )
        .returning(conversations.c.id)
    )
    count = len(changed.all())
    # Cevabı üreten süreç bu işareti saniyede bir arar ve cevabı durdurur (CancellationWatch).
    await session.execute(
        update(messages)
        .where(
            messages.c.role == "assistant",
            messages.c.status.in_(OPEN_STATUSES),
            messages.c.cancel_requested_at.is_(None),
            # Görsel durdurulamaz. Geç biten görseli media-jobs siler (tbl_deleted_accounts).
            messages.c.media_job_id.is_(None),
            messages.c.conversation_id.in_(
                select(conversations.c.id).where(conversations.c.workspace_id.in_(workspace_ids))
            ),
        )
        .values(cancel_requested_at=func.now())
    )
    return count
