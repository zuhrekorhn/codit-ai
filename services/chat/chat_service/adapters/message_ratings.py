"""Cevapların beğenileri PostgreSQL'de (ports/message_ratings.py'nin gerçek hali)."""

import uuid

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.tables import message_ratings
from chat_service.domain.message import Rating


class SqlMessageRatings:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def set(self, message_id: uuid.UUID, rating: Rating | None) -> None:
        async with self._engine.begin() as connection:
            if rating is None:
                await connection.execute(
                    delete(message_ratings).where(message_ratings.c.message_id == message_id)
                )
                return
            await connection.execute(
                insert(message_ratings)
                .values(message_id=message_id, rating=rating)
                .on_conflict_do_update(
                    index_elements=[message_ratings.c.message_id],
                    set_={"rating": rating, "rated_at": func.now()},
                )
            )
