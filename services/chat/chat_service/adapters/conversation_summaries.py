"""Sohbet özetlerinin PostgreSQL'de şifreli saklanması (ports/conversation_summaries.py)."""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.tables import conversation_summaries, conversations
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
        table = conversation_summaries
        async with self._engine.begin() as connection:
            await connection.execute(
                update(table)
                .where(
                    table.c.conversation_id == conversation_id,
                    table.c.to_seq <= to_seq,
                    table.c.activated_at.is_(None),
                )
                .values(activated_at=func.now())
            )

    async def claim(self, conversation_id: uuid.UUID) -> datetime | None:
        started_at = conversations.c.summary_started_at
        query = (
            update(conversations)
            .where(
                conversations.c.id == conversation_id,
                conversations.c.deleted_at.is_(None),
                or_(started_at.is_(None), started_at < func.now() - CLAIM_KEPT_FOR),
            )
            .values(summary_started_at=func.now())
            .returning(started_at)
        )
        async with self._engine.begin() as connection:
            claimed: datetime | None = (await connection.execute(query)).scalar_one_or_none()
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
                select(conversations.c.summary_started_at)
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
                .values(summary_started_at=None)
            )
            written = select(func.coalesce(func.max(conversation_summaries.c.to_seq), 0)).where(
                conversation_summaries.c.conversation_id == conversation_id
            )
            last = (await connection.execute(written)).scalar_one()
            if rows and sections[0].from_seq == last + 1:
                await connection.execute(insert(conversation_summaries), rows)
