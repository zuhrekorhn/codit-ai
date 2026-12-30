"""Misafir sınırının PostgreSQL'deki hali (ports/guest_settings.py arayüzünün gerçek hali)."""

from codit_platform.audit import write_audit_log
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.tables import audit_logs, guest_settings
from chat_service.domain.guest_settings import GuestSettings, SettingsEditor


class SqlGuestSettings:
    """Satırı migration yazar. Satır yoksa hata çıkar, misafir sınırsız yazamaz."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def read(self) -> GuestSettings:
        async with self._engine.connect() as connection:
            row = (await connection.execute(select(guest_settings))).one()
        return GuestSettings(row.max_characters)

    async def change(self, editor: SettingsEditor, settings: GuestSettings) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            # Aynı anda iki yönetici değiştirirse kayıttaki eski değer yine doğru olur.
            row = (await session.execute(select(guest_settings).with_for_update())).one()
            if row.max_characters == settings.max_characters:
                return
            values = {"max_characters": settings.max_characters}
            await session.execute(update(guest_settings).values(values))
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=editor.user_id,
                actor_roles=editor.roles,
                action="guest_settings.updated",
                target_type="guest_settings",
                target_id="1",
                before={"max_characters": row.max_characters},
                after=values,
            )
