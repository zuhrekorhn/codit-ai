"""Sohbet özetlerinin PostgreSQL'de şifreli saklanması (ports/conversation_summaries.py)."""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.tables import conversation_summaries
from chat_service.domain.summary import SummarySection
from chat_service.ports.content_cipher import ContentCipher, EncryptedValue, Purpose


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
