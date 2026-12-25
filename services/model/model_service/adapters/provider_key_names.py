"""Sağlayıcı anahtarlarının kimliği ve adı, PostgreSQL'de.

ports/provider_keys.py ve ports/key_choice.py arayüzlerinin gerçek hali.
"""

import uuid
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime

from sqlalchemy import ColumnElement, and_, delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import provider_key_closed_models, provider_keys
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

    async def live(self, provider: KeyProvider, model_id: uuid.UUID) -> Mapping[KeySlot, SavedKey]:
        closed = exists().where(
            provider_key_closed_models.c.key_id == provider_keys.c.id,
            provider_key_closed_models.c.model_id == model_id,
        )
        async with AsyncSession(self._engine) as session:
            rows = await _live(session, and_(provider_keys.c.is_active, ~closed))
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

    async def closed_models(self) -> Mapping[uuid.UUID, frozenset[uuid.UUID]]:
        columns = provider_key_closed_models.c
        closed: dict[uuid.UUID, set[uuid.UUID]] = {}
        async with self._engine.connect() as connection:
            for row in await connection.execute(select(columns.key_id, columns.model_id)):
                closed.setdefault(row.key_id, set()).add(row.model_id)
        return {key_id: frozenset(models) for key_id, models in closed.items()}

    async def set_model_open(
        self, key_id: uuid.UUID, model_id: uuid.UUID, *, is_open: bool
    ) -> None:
        columns = provider_key_closed_models.c
        async with self._engine.begin() as connection:
            if is_open:
                await connection.execute(
                    delete(provider_key_closed_models).where(
                        columns.key_id == key_id, columns.model_id == model_id
                    )
                )
            else:
                await connection.execute(
                    insert(provider_key_closed_models)
                    .values(key_id=key_id, model_id=model_id)
                    .on_conflict_do_nothing()
                )


async def _live(
    session: AsyncSession, is_open: ColumnElement[bool] | None = None
) -> dict[KeySlot, SavedKey]:
    """is_open verilmezse anahtarın kendi durumu döner."""
    columns = provider_keys.c
    if is_open is None:
        is_open = columns.is_active
    query = select(columns.provider, columns.slot, columns.id, columns.name, is_open).where(_LIVE)
    return {
        KeySlot(provider, slot): SavedKey(key_id, name, None, is_active)
        for provider, slot, key_id, name, is_active in await session.execute(query)
    }


def _row(slot: KeySlot, name: str) -> dict[str, object]:
    return {"id": uuid.uuid4(), "provider": slot.provider, "slot": slot.number, "name": name}
