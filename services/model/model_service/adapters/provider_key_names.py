"""Sağlayıcı anahtarlarının kimliği ve adı, PostgreSQL'de.

ports/provider_keys.py ve ports/key_choice.py arayüzlerinin gerçek hali.
"""

import uuid
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import provider_keys
from model_service.domain.provider_key import KeyProvider, KeySlot, SavedKey

_LIVE = provider_keys.c.removed_at.is_(None)
_ONE_PER_SLOT = [provider_keys.c.provider, provider_keys.c.slot]


class SqlProviderKeyNames:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def matched(self, saved: Mapping[KeySlot, datetime | None]) -> Mapping[KeySlot, SavedKey]:
        async with AsyncSession(self._engine) as session, session.begin():
            rows = await _live(session)
            gone = [row.id for slot, row in rows.items() if slot not in saved]
            unnamed = [slot for slot in saved if slot not in rows]
            if gone:
                await session.execute(
                    update(provider_keys)
                    .where(provider_keys.c.id.in_(gone))
                    .values(removed_at=func.now())
                )
            if unnamed:
                # Aynı anda açılan iki sayfa aynı satırı yazabilir, ilki geçerlidir.
                await session.execute(
                    insert(provider_keys)
                    .values([_row(slot, f"Anahtar {slot.number}") for slot in unnamed])
                    .on_conflict_do_nothing(index_elements=_ONE_PER_SLOT, index_where=_LIVE)
                )
            if gone or unnamed:
                rows = await _live(session)
        return {
            slot: replace(rows[slot], saved_at=saved_at)
            for slot, saved_at in saved.items()
            if slot in rows
        }

    async def live(self, provider: KeyProvider) -> Mapping[KeySlot, SavedKey]:
        async with AsyncSession(self._engine) as session:
            rows = await _live(session)
        return {slot: key for slot, key in rows.items() if slot.provider == provider}

    async def name(self, slot: KeySlot, name: str) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                insert(provider_keys)
                .values(_row(slot, name))
                .on_conflict_do_update(
                    index_elements=_ONE_PER_SLOT, index_where=_LIVE, set_={"name": name}
                )
            )

    async def set_active(self, slot: KeySlot, *, is_active: bool) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                update(provider_keys)
                .where(
                    provider_keys.c.provider == slot.provider,
                    provider_keys.c.slot == slot.number,
                    _LIVE,
                )
                .values(is_active=is_active)
            )


async def _live(session: AsyncSession) -> dict[KeySlot, SavedKey]:
    columns = provider_keys.c
    query = select(
        columns.provider, columns.slot, columns.id, columns.name, columns.is_active
    ).where(_LIVE)
    return {
        KeySlot(provider, slot): SavedKey(key_id, name, None, is_active)
        for provider, slot, key_id, name, is_active in await session.execute(query)
    }


def _row(slot: KeySlot, name: str) -> dict[str, object]:
    return {"id": uuid.uuid4(), "provider": slot.provider, "slot": slot.number, "name": name}
