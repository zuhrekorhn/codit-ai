"""chat'in temizlik adımları: silinen sohbetler, eski istek anahtarları, gönderilmiş ve
işlenmiş olaylar.

Süreler services/chat/SCHEMA.md'de. Satırlar şifresi açılmadan silinir, ana anahtar gerekmez.
"""

from collections.abc import Mapping
from datetime import timedelta

from codit_platform.cleanup import DeleteBatch, delete_old_rows, sent_events
from codit_platform.cleanup import processed_events as old_processed_events
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.tables import (
    conversations,
    idempotency_keys,
    message_contents,
    messages,
    outbox,
    processed_events,
)

# Bir sohbette yüzlerce mesaj olabilir, bu yüzden grup küçüktür.
CONVERSATION_BATCH = 20
REQUEST_KEYS_KEPT_FOR = timedelta(hours=24)


def cleanup_steps(engine: AsyncEngine) -> Mapping[str, DeleteBatch]:
    return {
        "tbl_conversations": _purge_conversations(engine),
        "tbl_idempotency_keys": delete_old_rows(
            engine, idempotency_keys, idempotency_keys.c.created_at, REQUEST_KEYS_KEPT_FOR
        ),
        "tbl_outbox": sent_events(engine, outbox),
        "tbl_processed_events": old_processed_events(engine, processed_events),
    }


def _purge_conversations(engine: AsyncEngine) -> DeleteBatch:
    """purge_after zamanı geçen sohbetleri mesajları, içerikleri ve anahtarlarıyla siler."""
    # Cevabı hâlâ açık olan sohbet bekler. Silinseydi cevabın olayı hiç yayınlanmazdı.
    has_open_answer = (
        select(messages.c.id)
        .where(
            messages.c.conversation_id == conversations.c.id,
            messages.c.status.in_(("pending", "streaming")),
        )
        .exists()
    )

    async def purge_batch() -> int:
        due = (
            select(conversations.c.id)
            .where(conversations.c.purge_after < func.now(), ~has_open_answer)
            .order_by(conversations.c.purge_after)
            .limit(CONVERSATION_BATCH)
            # Worker'ın başka bir kopyası aynı sohbetleri siliyorsa onlar atlanır.
            .with_for_update(skip_locked=True)
        )
        async with engine.begin() as connection:
            ids = (await connection.execute(due)).scalars().all()
            if not ids:
                return 0
            doomed = select(messages.c.id).where(messages.c.conversation_id.in_(ids))
            # Başka satırların gösterdiği satır en son silinir.
            for statement in (
                delete(message_contents).where(message_contents.c.message_id.in_(doomed)),
                delete(idempotency_keys).where(idempotency_keys.c.message_id.in_(doomed)),
                delete(messages).where(messages.c.conversation_id.in_(ids)),
                delete(conversations).where(conversations.c.id.in_(ids)),
            ):
                await connection.execute(statement)
        return len(ids)

    return purge_batch
