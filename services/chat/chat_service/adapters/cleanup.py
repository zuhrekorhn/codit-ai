"""chat'in temizlik adımları: silinen sohbetler, hesap silindikten sonra açılan sohbetler,
hesaba bağlanmamış misafir sohbetleri,
eski istek anahtarları, gönderilmiş ve işlenmiş olaylar.

Süreler services/chat/SCHEMA.md'de. Satırlar şifresi açılmadan silinir, ana anahtar gerekmez.
"""

from collections.abc import Mapping
from datetime import timedelta

from codit_platform.cleanup import DeleteBatch, delete_old_rows, sent_events
from codit_platform.cleanup import processed_events as old_processed_events
from codit_platform.deleted_accounts import may_get_late_data, old_deleted_accounts
from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.deleted_accounts import delete_conversations_of
from chat_service.adapters.purged_conversations import write_purged
from chat_service.adapters.tables import (
    conversation_summaries,
    conversations,
    deleted_accounts,
    idempotency_keys,
    message_contents,
    message_media_files,
    message_ratings,
    message_reports,
    messages,
    outbox,
    processed_events,
)
from chat_service.domain.deleted_account import DELETED_ACCOUNT_KEPT_FOR

# Bir sohbette yüzlerce mesaj olabilir, bu yüzden grup küçüktür.
CONVERSATION_BATCH = 20
REQUEST_KEYS_KEPT_FOR = timedelta(hours=24)
# Misafir üye olmazsa sohbeti bu kadar durur. Deneme oturumu account'ta da 7 gün yaşar.
GUEST_CONVERSATIONS_KEPT_FOR = timedelta(days=7)


def cleanup_steps(engine: AsyncEngine) -> Mapping[str, DeleteBatch]:
    return {
        "late_conversations": _delete_late_conversations(engine),
        "tbl_conversations": _purge_conversations(engine, conversations.c.purge_after < func.now()),
        # trial_session_id'ye bakılmaz, hesaba bağlanmış sohbette de doludur.
        "guest_conversations": _purge_conversations(
            engine,
            conversations.c.workspace_id.is_(None)
            & (conversations.c.created_at < func.now() - GUEST_CONVERSATIONS_KEPT_FOR),
        ),
        "tbl_idempotency_keys": delete_old_rows(
            engine, idempotency_keys, idempotency_keys.c.created_at, REQUEST_KEYS_KEPT_FOR
        ),
        "tbl_outbox": sent_events(engine, outbox),
        "tbl_processed_events": old_processed_events(engine, processed_events),
        "tbl_deleted_accounts": old_deleted_accounts(engine, deleted_accounts),
    }


def _delete_late_conversations(engine: AsyncEngine) -> DeleteBatch:
    """Hesap silindikten sonra, elde kalan token'la açılmış sohbetleri de siler."""
    workspace_ids = select(deleted_accounts.c.workspace_id).where(
        may_get_late_data(deleted_accounts)
    )

    async def delete_late() -> int:
        async with AsyncSession(engine) as session, session.begin():
            return await delete_conversations_of(session, workspace_ids, DELETED_ACCOUNT_KEPT_FOR)

    return delete_late


def _purge_conversations(engine: AsyncEngine, is_due: ColumnElement[bool]) -> DeleteBatch:
    """Zamanı gelen sohbetleri, onlara bağlı bütün satırlarla birlikte siler.

    Üye sohbeti için aynı transaction'da conversation.purged yazılır, media-jobs görselleri siler.
    Misafir görsel oluşturamaz, sohbetinin başka serviste verisi yoktur.
    """
    # Metin cevabı hâlâ açık olan sohbet bekler. Silinseydi cevabın olayı hiç yayınlanmazdı.
    # Görsel beklenmez: olayını media-jobs yayınlar, sohbet silindikten sonra biten görselin
    # dosyasını da kendisi siler (tbl_deleted_conversations).
    has_open_answer = (
        select(messages.c.id)
        .where(
            messages.c.conversation_id == conversations.c.id,
            messages.c.status.in_(("pending", "streaming")),
            messages.c.media_job_id.is_(None),
        )
        .exists()
    )

    async def purge_batch() -> int:
        due = (
            select(conversations.c.id, conversations.c.workspace_id)
            .where(is_due, ~has_open_answer)
            .order_by(conversations.c.created_at)
            .limit(CONVERSATION_BATCH)
            # Worker'ın başka bir kopyası aynı sohbetleri siliyorsa onlar atlanır.
            .with_for_update(skip_locked=True)
        )
        async with AsyncSession(engine) as session, session.begin():
            rows = (await session.execute(due)).all()
            if not rows:
                return 0
            ids = [row.id for row in rows]
            doomed = select(messages.c.id).where(messages.c.conversation_id.in_(ids))
            # Başka satırların gösterdiği satır en son silinir.
            for statement in (
                delete(message_contents).where(message_contents.c.message_id.in_(doomed)),
                delete(message_ratings).where(message_ratings.c.message_id.in_(doomed)),
                delete(message_reports).where(message_reports.c.message_id.in_(doomed)),
                delete(message_media_files).where(message_media_files.c.message_id.in_(doomed)),
                delete(idempotency_keys).where(idempotency_keys.c.message_id.in_(doomed)),
                delete(messages).where(messages.c.conversation_id.in_(ids)),
                delete(conversation_summaries).where(
                    conversation_summaries.c.conversation_id.in_(ids)
                ),
                delete(conversations).where(conversations.c.id.in_(ids)),
            ):
                await session.execute(statement)
            for row in rows:
                if row.workspace_id is not None:
                    await write_purged(session, row.id, row.workspace_id)
        return len(ids)

    return purge_batch
