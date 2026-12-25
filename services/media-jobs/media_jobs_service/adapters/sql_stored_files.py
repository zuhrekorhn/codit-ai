"""Dosyaların satırları, PostgreSQL'de (ports/stored_files.py'nin gerçek hali)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import short_transaction
from media_jobs_service.adapters.tables import media_files
from media_jobs_service.ports.stored_files import StoredFile


class SqlStoredFiles:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def readable(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> StoredFile | None:
        statement = select(media_files).where(
            media_files.c.id == file_id,
            media_files.c.workspace_id == workspace_id,
            # Silme başlayınca anahtar boşalır (SCHEMA.md, "Dosyanın silinmesi").
            media_files.c.deleted_at.is_(None),
        )
        async with short_transaction(self._engine) as connection:
            row = (await connection.execute(statement)).one_or_none()
        if row is None:
            return None
        return StoredFile(
            id=row.id,
            workspace_id=row.workspace_id,
            origin=row.origin,
            object_key=row.object_key,
            content_type=row.content_type,
            size_bytes=row.size_bytes,
            key_encrypted=row.key_encrypted,
            master_key_id=row.master_key_id,
        )
