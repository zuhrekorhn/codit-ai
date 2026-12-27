"""Denetim ayarlarının PostgreSQL'deki hali (ports/moderation_topics.py)."""

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, Select, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import audit_logs, moderation_thresholds, moderation_topics
from model_service.domain.managed_model import Actor
from model_service.domain.moderation_topic import (
    ModerationLevel,
    ModerationTopic,
    TopicNotFoundError,
)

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

    async def update(
        self, actor: Actor, channel: str, topic: str, is_enabled: bool | None, level: str | None
    ) -> ModerationTopic:
        async with AsyncSession(self._engine) as session, session.begin():
            # Satırı kilitliyorum ki aynı anda iki yönetici değiştirdiğinde kayıttaki eski
            # değer yine doğru olsun.
            before = (await session.execute(_row(channel, topic).with_for_update())).one_or_none()
            if before is None:
                raise TopicNotFoundError
            wanted = {
                "is_enabled": before.is_enabled if is_enabled is None else is_enabled,
                "level": before.level if level is None else level,
            }
            changed = any(getattr(before, name) != value for name, value in wanted.items())
            if changed:
                await session.execute(
                    update(moderation_topics)
                    .where(
                        moderation_topics.c.channel == channel,
                        moderation_topics.c.topic == topic,
                    )
                    .values(**wanted, updated_by=actor.user_id, updated_at=func.now())
                )
                await write_audit_log(
                    session,
                    audit_logs,
                    actor_user_id=actor.user_id,
                    actor_roles=actor.roles,
                    action="moderation_topic.updated",
                    target_type="moderation_topic",
                    target_id=f"{channel}/{topic}",
                    before={name: getattr(before, name) for name in wanted},
                    after=wanted,
                )
            after = (await session.execute(_row(channel, topic))).one()
            levels = _by_topic(await session.execute(_thresholds(channel, topic)))
            return _topic(after, levels[(channel, topic)])


def _row(channel: str, topic: str) -> Select[Any]:
    return select(moderation_topics).where(
        moderation_topics.c.channel == channel, moderation_topics.c.topic == topic
    )


def _thresholds(channel: str, topic: str) -> Select[Any]:
    return select(moderation_thresholds).where(
        moderation_thresholds.c.channel == channel, moderation_thresholds.c.topic == topic
    )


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
