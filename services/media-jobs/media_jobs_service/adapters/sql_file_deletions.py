"""Silinecek dosyaların satırları (ports/file_deletions.py'nin gerçek hali, SCHEMA.md).

Depo çağrısı sürerken transaction açık tutulmaz. İki worker kopyası aynı dosyayı alırsa ikisi de
nesneyi siler ve satırı unutur. İkisi de zararsızdır.
"""

import uuid

from sqlalchemy import ColumnElement, delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from media_jobs_service.adapters.tables import media_files, media_jobs
from media_jobs_service.ports.file_deletions import MarkedFile

_MARKED = media_files.c.deleted_at.is_not(None)


async def mark_files(session: AsyncSession, chosen: ColumnElement[bool]) -> int:
    """Seçilen dosyaların anahtarını siler. Dosyalar o andan sonra açılamaz.

    Olay işleyicileri bunu olayın transaction'ında çağırır. Zaten işaretli dosyaya dokunmaz,
    işaretlenen dosya sayısını döner.
    """
    result = await session.execute(
        update(media_files)
        .where(chosen, media_files.c.deleted_at.is_(None))
        .values(deleted_at=func.now(), key_encrypted=None, master_key_id=None)
    )
    return result.rowcount  # type: ignore[attr-defined, no-any-return]


class SqlFileDeletions:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def marked_files(self, *, limit: int) -> list[MarkedFile]:
        query = (
            select(media_files.c.id, media_files.c.object_key)
            .where(_MARKED)
            .order_by(media_files.c.deleted_at, media_files.c.id)
            .limit(limit)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return [MarkedFile(row.id, row.object_key) for row in rows]

    async def forget(self, file_id: uuid.UUID) -> None:
        async with self._engine.begin() as connection:
            job_id = await connection.scalar(
                delete(media_files)
                .where(media_files.c.id == file_id, _MARKED)
                .returning(media_files.c.job_id)
            )
            if job_id is None:
                return
            # Bitmemiş işe dokunulmaz, süpürme rezervini o satırla iptal ediyor.
            others = exists().where(media_files.c.job_id == media_jobs.c.id)
            await connection.execute(
                delete(media_jobs).where(
                    media_jobs.c.id == job_id,
                    media_jobs.c.status.in_(("completed", "failed")),
                    ~others,
                )
            )
