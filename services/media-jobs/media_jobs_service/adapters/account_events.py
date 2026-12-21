"""account'un user.deleted olayı: silinen alanların görselleri (DATA_RETENTION.md).

Sözleşme: contracts/events/user.deleted.v1.json. Dosyalar olayın transaction'ında işaretlenir,
yani anahtarları o anda silinir. Nesneleri ve satırları silme döngüsü siler
(application/file_cleanup.py).
"""

import uuid

from codit_platform.consumer import Event
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from media_jobs_service.adapters.payload import parse_payload
from media_jobs_service.adapters.sql_file_deletions import delete_fileless_jobs, mark_files
from media_jobs_service.adapters.tables import deleted_accounts, media_files, media_jobs


class _UserDeleted(BaseModel):
    user_id: uuid.UUID
    workspace_ids: tuple[uuid.UUID, ...]


async def delete_account(session: AsyncSession, event: Event) -> None:
    payload = parse_payload(_UserDeleted, event)
    if not payload.workspace_ids:
        return
    # Alan listede kaldıkça geç gelen dosyası da silinir, yeni işi açılmaz.
    await session.execute(
        insert(deleted_accounts)
        .values([{"workspace_id": ws, "user_id": payload.user_id} for ws in payload.workspace_ids])
        .on_conflict_do_nothing()
    )
    await mark_files(session, media_files.c.workspace_id.in_(payload.workspace_ids))
    await delete_fileless_jobs(session, media_jobs.c.workspace_id.in_(payload.workspace_ids))
