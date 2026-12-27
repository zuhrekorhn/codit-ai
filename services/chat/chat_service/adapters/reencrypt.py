"""Eski veri anahtarlarıyla şifrelenmiş değerleri etkin anahtarla yeniden şifreler (ADR 0009).

Site açıkken çalışır. Satırlar küçük parçalar halinde kilitlenir ve her parça ayrı kaydedilir.
İş yarıda kalırsa yeniden çalıştırmak yeter, çünkü yapılacak iş satırın kendi anahtarından
anlaşılır. İsteklerin hash'leri 24 saatte silindiği için onlara dokunulmaz.
"""

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import Column, ScalarSelect, Table, func, select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import (
    conversation_summaries,
    conversations,
    data_keys,
    message_contents,
)
from chat_service.ports.content_cipher import DecryptionError, EncryptedValue, Purpose

logger = logging.getLogger(__name__)

BATCH_SIZE = 200


@dataclass(frozen=True)
class _Encrypted:
    """Şifreli bir sütun. id, değerin bağlı olduğu satır kimliğidir."""

    purpose: Purpose
    table: Table
    id: Column[uuid.UUID]
    value: Column[bytes]
    key_id: Column[str]


_COLUMNS = (
    _Encrypted(
        Purpose.TITLE,
        conversations,
        conversations.c.id,
        conversations.c.title_encrypted,
        conversations.c.title_key_id,
    ),
    _Encrypted(
        Purpose.BODY,
        message_contents,
        message_contents.c.message_id,
        message_contents.c.body_encrypted,
        message_contents.c.key_id,
    ),
    _Encrypted(
        Purpose.SUMMARY,
        conversation_summaries,
        conversation_summaries.c.id,
        conversation_summaries.c.body_encrypted,
        conversation_summaries.c.key_id,
    ),
)


@dataclass(frozen=True)
class Reencrypted:
    changed: int
    unreadable: int
    # İş bitince eski anahtarla kalan değerler: açılamayanlar ve o sırada kullanılanlar.
    remaining: int


async def reencrypt_old_values(
    engine: AsyncEngine, cipher: DataKeyCipher, *, batch_size: int = BATCH_SIZE
) -> Reencrypted:
    """cipher'ın anahtarları yüklenmiş olmalıdır."""
    changed = unreadable = remaining = 0
    for column in _COLUMNS:
        last_id: uuid.UUID | None = None
        while True:
            async with engine.begin() as connection:
                batch = await _next_batch(connection, column, last_id, batch_size)
                for id_, value in batch:
                    if await _reencrypt(connection, cipher, column, id_, value):
                        changed += 1
                    else:
                        unreadable += 1
            if not batch:
                break
            last_id = batch[-1][0]
            logger.info("reencrypt.progress", extra={"kind": column.purpose, "changed": changed})
        remaining += await _count_old(engine, column)
    return Reencrypted(changed, unreadable, remaining)


async def _next_batch(
    connection: AsyncConnection, column: _Encrypted, last_id: uuid.UUID | None, size: int
) -> list[tuple[uuid.UUID, EncryptedValue]]:
    query = (
        select(column.id, column.key_id, column.value)
        .where(column.key_id != _active_key())
        .order_by(column.id)
        .limit(size)
        # Kullanılan satır beklenmez, atlanır. Beklenseydi sohbet silmeyle birbirini
        # kilitleyebilirdi. key_share: sohbete o sırada mesaj eklenebilir.
        .with_for_update(skip_locked=True, key_share=True)
    )
    if last_id is not None:
        query = query.where(column.id > last_id)
    rows = (await connection.execute(query)).all()
    return [(id_, EncryptedValue(key_id, value)) for id_, key_id, value in rows]


async def _reencrypt(
    connection: AsyncConnection,
    cipher: DataKeyCipher,
    column: _Encrypted,
    id_: uuid.UUID,
    old: EncryptedValue,
) -> bool:
    try:
        plaintext = await cipher.decrypt(column.purpose, id_, old)
    except DecryptionError:
        logger.error("reencrypt.unreadable", extra={"kind": column.purpose, "row_id": str(id_)})
        return False
    new = cipher.encrypt(column.purpose, id_, plaintext)
    await connection.execute(
        update(column.table)
        .where(column.id == id_)
        .values({column.value: new.ciphertext, column.key_id: new.key_id})
    )
    return True


async def _count_old(engine: AsyncEngine, column: _Encrypted) -> int:
    query = select(func.count()).where(column.key_id != _active_key())
    async with engine.connect() as connection:
        return (await connection.execute(query)).scalar_one()


def _active_key() -> ScalarSelect[str]:
    return select(data_keys.c.id).where(data_keys.c.status == "active").scalar_subquery()
