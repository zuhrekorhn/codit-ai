"""Yükleme sınırının PostgreSQL'deki hali (ports/upload_settings.py arayüzünün gerçek hali)."""

from codit_platform.audit import write_audit_log
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import short_session, short_transaction
from media_jobs_service.adapters.tables import audit_logs, upload_settings
from media_jobs_service.domain.upload_settings import SettingsEditor, UploadSettings


class SqlUploadSettings:
    """Satırı migration yazar. Satır yoksa hata çıkar, kimse sınırsız yükleyemez."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def read(self) -> UploadSettings:
        async with short_transaction(self._engine) as connection:
            row = (await connection.execute(select(upload_settings))).one()
        return UploadSettings(row.images_per_hour)

    async def change(self, editor: SettingsEditor, settings: UploadSettings) -> None:
        async with short_session(self._engine) as session:
            # Aynı anda iki yönetici değiştirirse kayıttaki eski değer yine doğru olur.
            row = (await session.execute(select(upload_settings).with_for_update())).one()
            if row.images_per_hour == settings.images_per_hour:
                return
            values = {"images_per_hour": settings.images_per_hour}
            await session.execute(update(upload_settings).values(values))
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=editor.user_id,
                actor_roles=editor.roles,
                action="upload_settings.updated",
                target_type="upload_settings",
                target_id="1",
                before={"images_per_hour": row.images_per_hour},
                after=values,
            )
