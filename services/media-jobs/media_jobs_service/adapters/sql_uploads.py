"""Yüklenen görsellerin satırları, PostgreSQL'de (ports/uploads.py'nin gerçek hali)."""

import uuid
from collections.abc import Sequence
from dataclasses import asdict
from datetime import timedelta

from sqlalchemy import exists, func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import short_transaction
from media_jobs_service.adapters.tables import deleted_accounts, media_files
from media_jobs_service.ports.job_results import NewFile
from media_jobs_service.ports.uploads import AttachableFile, UploadState


class SqlUploads:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def state(self, workspace_id: uuid.UUID, *, within: timedelta) -> UploadState:
        deleted = exists().where(deleted_accounts.c.workspace_id == workspace_id)
        recent = (
            select(func.count())
            .where(
                media_files.c.workspace_id == workspace_id,
                media_files.c.origin == "uploaded",
                media_files.c.created_at > func.now() - within,
            )
            .scalar_subquery()
        )
        async with short_transaction(self._engine) as connection:
            row = (await connection.execute(select(deleted, recent))).one()
        return UploadState(is_deleted=row[0], recent=row[1])

    async def add(self, workspace_id: uuid.UUID, file: NewFile) -> None:
        values = asdict(file) | {"workspace_id": workspace_id, "origin": "uploaded"}
        async with short_transaction(self._engine) as connection:
            await connection.execute(insert(media_files).values(values))

    async def attachable(
        self, workspace_id: uuid.UUID, file_ids: Sequence[uuid.UUID], *, newer_than: timedelta
    ) -> list[AttachableFile]:
        query = select(media_files.c.id, media_files.c.width, media_files.c.height).where(
            media_files.c.id.in_(file_ids),
            media_files.c.workspace_id == workspace_id,
            media_files.c.origin == "uploaded",
            media_files.c.conversation_id.is_(None),
            media_files.c.deleted_at.is_(None),
            media_files.c.created_at > func.now() - newer_than,
        )
        async with short_transaction(self._engine) as connection:
            rows = (await connection.execute(query)).all()
        return [AttachableFile(row.id, row.width, row.height) for row in rows]
