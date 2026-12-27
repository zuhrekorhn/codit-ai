"""Cevapların şikâyetleri PostgreSQL'de (ports/message_reports.py'nin gerçek hali)."""

import logging
import uuid
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.tables import audit_logs, conversations, message_reports, messages
from chat_service.domain.report import (
    Report,
    ReportCount,
    ReportNotFoundError,
    ReportPosition,
    Reviewer,
    StoredReport,
)
from chat_service.ports.content_cipher import (
    ContentCipher,
    DecryptionError,
    EncryptedValue,
    Purpose,
)

logger = logging.getLogger(__name__)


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

    async def latest(
        self, *, is_reviewed: bool | None, after: ReportPosition | None, limit: int
    ) -> list[StoredReport]:
        order = (message_reports.c.created_at, message_reports.c.message_id)
        query = (
            select(
                message_reports,
                messages.c.model_id,
                messages.c.media_job_id.is_not(None).label("is_image"),
                conversations.c.workspace_id,
            )
            .join(messages, messages.c.id == message_reports.c.message_id)
            .join(conversations, conversations.c.id == messages.c.conversation_id)
            .order_by(*(column.desc() for column in order))
            .limit(limit)
        )
        if is_reviewed is not None:
            query = query.where(message_reports.c.reviewed_at.is_not(None) == is_reviewed)
        if after is not None:
            query = query.where(tuple_(*order) < (after.created_at, after.message_id))
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return [await self._stored(row) for row in rows]

    async def _stored(self, row: Row[Any]) -> StoredReport:
        note, is_unreadable = None, False
        if row.note_encrypted is not None:
            value = EncryptedValue(row.note_key_id, row.note_encrypted)
            try:
                opened = await self._cipher.decrypt(Purpose.REPORT_NOTE, row.message_id, value)
                note = opened.decode()
            except DecryptionError:
                is_unreadable = True
                logger.error("report.note_unreadable", extra={"message_id": str(row.message_id)})
        return StoredReport(
            message_id=row.message_id,
            workspace_id=row.workspace_id,
            model_id=row.model_id,
            is_image=row.is_image,
            report=Report(row.reason, note),
            is_note_unreadable=is_unreadable,
            created_at=row.created_at,
            reviewed_at=row.reviewed_at,
        )

    async def counts(self) -> list[ReportCount]:
        count = func.count().label("count")
        query = (
            select(messages.c.model_id, message_reports.c.reason, count)
            .join(messages, messages.c.id == message_reports.c.message_id)
            .group_by(messages.c.model_id, message_reports.c.reason)
            .order_by(count.desc(), messages.c.model_id, message_reports.c.reason)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return [ReportCount(model_id, reason, number) for model_id, reason, number in rows]

    async def review(self, reviewer: Reviewer, message_id: uuid.UUID) -> None:
        is_this = message_reports.c.message_id == message_id
        async with AsyncSession(self._engine) as session, session.begin():
            # İki yönetici aynı anda basarsa ikincisi satır bulamaz, tek kayıt yazılır.
            marked = await session.execute(
                update(message_reports)
                .where(is_this, message_reports.c.reviewed_at.is_(None))
                .values(reviewed_at=func.now())
                .returning(message_reports.c.message_id)
            )
            if marked.one_or_none() is None:
                found = await session.execute(select(message_reports.c.message_id).where(is_this))
                if found.one_or_none() is None:
                    raise ReportNotFoundError
                return
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=reviewer.user_id,
                actor_roles=reviewer.roles,
                action="report.reviewed",
                target_type="report",
                target_id=str(message_id),
            )
