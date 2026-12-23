"""Sohbet özetlerinin PostgreSQL'de şifreli saklanması (ports/conversation_summaries.py)."""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import Update, false, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.owned import visible_to
from chat_service.adapters.tables import (
    conversation_summaries,
    conversations,
    message_contents,
    message_media_files,
    messages,
)
from chat_service.domain.context import SectionSize, StoredContext, TurnSize
from chat_service.domain.owner import Owner
from chat_service.domain.summary import SummarySection
from chat_service.ports.content_cipher import ContentCipher, EncryptedValue, Purpose

# Özetleyen süreç çökerse sohbet bu kadar sonra yeniden özetlenebilir. Bir çalışmanın en uzun
# süresinden (application/prepare_summaries.py, RUN_SECONDS) uzun olmalı.
CLAIM_KEPT_FOR = timedelta(minutes=5)


class SqlConversationSummaries:
    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def sections(self, conversation_id: uuid.UUID) -> list[SummarySection]:
        table = conversation_summaries
        query = (
            select(table)
            .where(table.c.conversation_id == conversation_id)
            .order_by(table.c.from_seq)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        # Şifre, bağlantı havuza döndükten sonra çözülür (adapters/conversations.py'deki gibi).
        sections = []
        for row in rows:
            value = EncryptedValue(row.key_id, row.body_encrypted)
            text = (await self._cipher.decrypt(Purpose.SUMMARY, row.id, value)).decode()
            is_active = row.activated_at is not None
            sections.append(SummarySection(row.from_seq, row.to_seq, text, is_active))
        return sections

    async def activate(self, conversation_id: uuid.UUID, to_seq: int) -> None:
        query = _activation(conversation_id).where(conversation_summaries.c.to_seq <= to_seq)
        async with self._engine.begin() as connection:
            await connection.execute(query)

    async def context(self, owner: Owner, conversation_id: uuid.UUID) -> StoredContext | None:
        started_at = conversations.c.summary_started_at
        conversation = select(
            conversations.c.summary_use_now,
            func.coalesce(started_at >= func.now() - CLAIM_KEPT_FOR, false()).label("is_running"),
        ).where(conversations.c.id == conversation_id, *visible_to(owner))
        # Güncel cevap, metni olan en büyük başarılı sürümdür (domain/history.py).
        turns = (
            select(
                messages.c.seq,
                messages.c.role,
                func.octet_length(message_contents.c.body_encrypted),
            )
            .ext(distinct_on(messages.c.seq, messages.c.role))
            .join(message_contents, message_contents.c.message_id == messages.c.id)
            .where(
                messages.c.conversation_id == conversation_id,
                messages.c.status.in_(("completed", "cancelled")),
            )
            .order_by(messages.c.seq, messages.c.role, messages.c.variant.desc())
        )
        attached = (
            select(messages.c.seq, func.count().label("images"))
            .join(message_media_files, message_media_files.c.message_id == messages.c.id)
            .where(messages.c.conversation_id == conversation_id, messages.c.role == "user")
            .group_by(messages.c.seq)
        )
        table = conversation_summaries
        sections = (
            select(
                table.c.to_seq,
                func.octet_length(table.c.body_encrypted).label("size"),
                table.c.activated_at,
            )
            .where(table.c.conversation_id == conversation_id)
            .order_by(table.c.from_seq)
        )
        async with self._engine.connect() as connection:
            found = (await connection.execute(conversation)).one_or_none()
            if found is None:
                return None
            sizes: dict[int, dict[str, int]] = {}
            for seq, role, size in await connection.execute(turns):
                sizes.setdefault(seq, {})[role] = size
            images = {row.seq: row.images for row in await connection.execute(attached)}
            rows = (await connection.execute(sections)).all()
        return StoredContext(
            # Metni olmayan sorunun da içerik satırı vardır, yani sıralarda boşluk olmaz.
            tuple(
                TurnSize(turn["user"], turn.get("assistant", 0), images.get(seq, 0))
                for seq, turn in sizes.items()
            ),
            tuple(SectionSize(row.to_seq, row.size, row.activated_at is not None) for row in rows),
            is_running=found.is_running,
            is_requested=found.summary_use_now,
        )

    async def claim(self, conversation_id: uuid.UUID, *, use_now: bool = False) -> datetime | None:
        started_at = conversations.c.summary_started_at
        query = (
            update(conversations)
            .where(
                conversations.c.id == conversation_id,
                conversations.c.deleted_at.is_(None),
                or_(started_at.is_(None), started_at < func.now() - CLAIM_KEPT_FOR),
            )
            .values(summary_started_at=func.now(), summary_use_now=use_now)
            .returning(started_at)
        )
        async with self._engine.begin() as connection:
            claimed: datetime | None = (await connection.execute(query)).scalar_one_or_none()
            if claimed is None and use_now:
                # İşi süren kopya bitirince bakar.
                await connection.execute(
                    update(conversations)
                    .where(conversations.c.id == conversation_id, started_at.is_not(None))
                    .values(summary_use_now=True)
                )
        return claimed

    async def finish(
        self, conversation_id: uuid.UUID, claim: datetime, sections: Sequence[SummarySection]
    ) -> None:
        rows = []
        for section in sections:
            row_id = uuid.uuid4()
            body = self._cipher.encrypt(Purpose.SUMMARY, row_id, section.text.encode())
            rows.append(
                {
                    "id": row_id,
                    "conversation_id": conversation_id,
                    "from_seq": section.from_seq,
                    "to_seq": section.to_seq,
                    "body_encrypted": body.ciphertext,
                    "key_id": body.key_id,
                }
            )
        async with self._engine.begin() as connection:
            # Satır kilitlenir. Sohbeti silen istek önce davrandıysa özet yazılmaz.
            locked = await connection.execute(
                select(conversations.c.summary_started_at, conversations.c.summary_use_now)
                .where(conversations.c.id == conversation_id, conversations.c.deleted_at.is_(None))
                .with_for_update()
            )
            row = locked.one_or_none()
            # Ayırmanın süresi dolup başka bir kopya aldıysa bölümleri o yazar.
            if row is None or row.summary_started_at != claim:
                return
            await connection.execute(
                update(conversations)
                .where(conversations.c.id == conversation_id)
                .values(summary_started_at=None, summary_use_now=False)
            )
            written = select(func.coalesce(func.max(conversation_summaries.c.to_seq), 0)).where(
                conversation_summaries.c.conversation_id == conversation_id
            )
            last = (await connection.execute(written)).scalar_one()
            if rows and sections[0].from_seq == last + 1:
                await connection.execute(insert(conversation_summaries), rows)
            if row.summary_use_now:
                await connection.execute(_activation(conversation_id))


def _activation(conversation_id: uuid.UUID) -> Update:
    table = conversation_summaries
    return (
        update(table)
        .where(table.c.conversation_id == conversation_id, table.c.activated_at.is_(None))
        .values(activated_at=func.now())
    )
