"""Yüklenen görsellerin satırları, PostgreSQL'de (ports/uploads.py'nin gerçek hali)."""

import uuid
from dataclasses import asdict
from datetime import timedelta

from sqlalchemy import exists, func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import short_transaction
from media_jobs_service.adapters.tables import deleted_accounts, media_files
from media_jobs_service.ports.job_results import NewFile
from media_jobs_service.ports.uploads import UploadState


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
