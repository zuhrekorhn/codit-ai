"""Görselli sohbetler, PostgreSQL'de (ports/media_conversations.py)."""

from datetime import datetime

from sqlalchemy import func, select, tuple_, union_all
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import short_transaction
from media_jobs_service.adapters.tables import (
    deleted_accounts,
    deleted_conversations,
    media_files,
    media_jobs,
)
from media_jobs_service.ports.media_conversations import MediaConversation


class SqlMediaConversations:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def older_than(
        self, created_before: datetime, *, after: MediaConversation | None, limit: int
    ) -> list[MediaConversation]:
        # Üretilen dosyanın sohbeti işinde yazar. Yüklenen dosyanın işi yoktur, sohbeti kendi
        # satırındadır.
        uploads = select(
            media_files.c.conversation_id, media_files.c.workspace_id, media_files.c.created_at
        ).where(media_files.c.job_id.is_(None), media_files.c.conversation_id.is_not(None))
        jobs = select(
            media_jobs.c.conversation_id, media_jobs.c.workspace_id, media_jobs.c.created_at
        )
        media = union_all(jobs, uploads).subquery()
        key = tuple_(media.c.conversation_id, media.c.workspace_id)
        purged = select(
            deleted_conversations.c.conversation_id, deleted_conversations.c.workspace_id
        )
        closed = select(deleted_accounts.c.workspace_id)
        query = (
            select(media.c.conversation_id, media.c.workspace_id)
            .where(key.not_in(purged), media.c.workspace_id.not_in(closed))
            .group_by(media.c.conversation_id, media.c.workspace_id)
            .having(func.max(media.c.created_at) < created_before)
            .order_by(media.c.conversation_id, media.c.workspace_id)
            .limit(limit)
        )
        if after is not None:
            query = query.where(key > tuple_(after.conversation_id, after.workspace_id))
        async with short_transaction(self._engine) as connection:
            rows = (await connection.execute(query)).all()
        return [MediaConversation(row.conversation_id, row.workspace_id) for row in rows]
