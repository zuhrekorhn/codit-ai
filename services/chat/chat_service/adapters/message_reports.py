"""Cevapların şikâyetleri PostgreSQL'de (ports/message_reports.py'nin gerçek hali)."""

import uuid

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.tables import message_reports
from chat_service.domain.report import Report
from chat_service.ports.content_cipher import ContentCipher, Purpose


class SqlMessageReports:
    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def add(self, message_id: uuid.UUID, report: Report) -> None:
        note = None
        if report.note is not None:
            note = self._cipher.encrypt(Purpose.REPORT_NOTE, message_id, report.note.encode())
        async with self._engine.begin() as connection:
            await connection.execute(
                insert(message_reports)
                .values(
                    message_id=message_id,
                    reason=report.reason,
                    note_encrypted=None if note is None else note.ciphertext,
                    note_key_id=None if note is None else note.key_id,
                )
                .on_conflict_do_nothing(index_elements=[message_reports.c.message_id])
            )
