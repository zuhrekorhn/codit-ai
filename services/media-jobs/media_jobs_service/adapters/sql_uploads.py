"""Yüklenen görsellerin satırları, PostgreSQL'de (ports/uploads.py'nin gerçek hali)."""

import uuid
from dataclasses import asdict

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import short_transaction
from media_jobs_service.adapters.tables import media_files
from media_jobs_service.ports.job_results import NewFile


class SqlUploads:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add(self, workspace_id: uuid.UUID, file: NewFile) -> None:
        values = asdict(file) | {"workspace_id": workspace_id, "origin": "uploaded"}
        async with short_transaction(self._engine) as connection:
            await connection.execute(insert(media_files).values(values))
