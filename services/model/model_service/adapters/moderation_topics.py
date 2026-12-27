"""Denetim ayarlarının PostgreSQL'deki hali (ports/moderation_topics.py)."""

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import moderation_thresholds, moderation_topics
from model_service.domain.moderation_topic import ModerationLevel, ModerationTopic

# Kademeleri panelde hep aynı sırada göstermek için. Sözlük anahtarı sıraya girmediğinden
# veritabanı sırasına güvenmiyorum.
LEVEL_ORDER = ("fixed", "low", "medium", "high")


class SqlModerationTopics:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def all(self) -> list[ModerationTopic]:
        async with AsyncSession(self._engine) as session:
            rows = await session.execute(
                select(moderation_topics).order_by(
                    moderation_topics.c.channel, moderation_topics.c.topic
                )
            )
            found = await session.execute(select(moderation_thresholds))
            levels = _by_topic(found)
            return [_topic(row, levels[(row.channel, row.topic)]) for row in rows]


def _by_topic(
    rows: Iterable[Row[Any]],
) -> defaultdict[tuple[str, str], list[ModerationLevel]]:
    levels: defaultdict[tuple[str, str], list[ModerationLevel]] = defaultdict(list)
    for row in rows:
        levels[(row.channel, row.topic)].append(
            ModerationLevel(row.level, float(row.threshold), row.caught, row.total)
        )
    for found in levels.values():
        found.sort(key=lambda level: LEVEL_ORDER.index(level.level))
    return levels


def _topic(row: Row[Any], levels: list[ModerationLevel]) -> ModerationTopic:
    return ModerationTopic(
        channel=row.channel,
        topic=row.topic,
        is_enabled=row.is_enabled,
        level=row.level,
        is_supported=row.is_supported,
        levels=levels,
        measured_at=row.measured_at,
        measured_with=row.measured_with,
        updated_by=row.updated_by,
        updated_at=row.updated_at,
    )
