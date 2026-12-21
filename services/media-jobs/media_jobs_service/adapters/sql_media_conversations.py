"""Görselli sohbetler, PostgreSQL'de (ports/media_conversations.py)."""

from datetime import datetime

from sqlalchemy import func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import short_transaction
from media_jobs_service.adapters.tables import deleted_accounts, deleted_conversations, media_jobs
from media_jobs_service.ports.media_conversations import MediaConversation


class SqlMediaConversations:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def older_than(
        self, created_before: datetime, *, after: MediaConversation | None, limit: int
    ) -> list[MediaConversation]:
        # Bugün her dosyanın bir işi var, bu yüzden işlere bakmak yeter. Yüklenen dosya gelince
        # (işi olmayan dosya) dosya tablosu da eklenmeli.
        key = tuple_(media_jobs.c.conversation_id, media_jobs.c.workspace_id)
        purged = select(
            deleted_conversations.c.conversation_id, deleted_conversations.c.workspace_id
        )
        closed = select(deleted_accounts.c.workspace_id)
        query = (
            select(media_jobs.c.conversation_id, media_jobs.c.workspace_id)
            .where(key.not_in(purged), media_jobs.c.workspace_id.not_in(closed))
            .group_by(media_jobs.c.conversation_id, media_jobs.c.workspace_id)
            .having(func.max(media_jobs.c.created_at) < created_before)
            .order_by(media_jobs.c.conversation_id, media_jobs.c.workspace_id)
            .limit(limit)
        )
        if after is not None:
            query = query.where(key > tuple_(after.conversation_id, after.workspace_id))
        async with short_transaction(self._engine) as connection:
            rows = (await connection.execute(query)).all()
        return [MediaConversation(row.conversation_id, row.workspace_id) for row in rows]
