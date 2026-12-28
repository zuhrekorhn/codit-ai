"""Engellenen isteklerin PostgreSQL'deki hali (ports/moderation_blocks.py)."""

import logging
from collections.abc import Sequence

from sqlalchemy import insert, select, tuple_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.tables import moderation_blocks
from model_service.domain.moderation_block import BlockedRequest, BlockFilter, BlockPosition
from model_service.domain.moderation_decision import ModerationDecision

logger = logging.getLogger(__name__)


class SqlModerationBlocks:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def write(self, channel: str, decision: ModerationDecision) -> None:
        if decision.is_allowed or decision.score is None:
            return
        row = {
            "channel": channel,
            "topic": decision.topic,
            "level": decision.level,
            # Sütun üç basamak tutuyor, sağlayıcının verdiği uzun ondalığı oraya yuvarlıyorum.
            "score": round(decision.score, 3),
            "threshold": decision.threshold,
            "provider_version": decision.provider_version,
        }
        try:
            async with self._engine.begin() as connection:
                await connection.execute(insert(moderation_blocks).values(**row))
        except SQLAlchemyError:
            # Kaydın tutulamaması isteğin geçmesine yol açmamalı, karar zaten verildi. Log'a
            # isteğin metni yazılmaz.
            logger.warning("moderation.block_not_saved", extra={"channel": channel})

    async def latest(
        self, wanted: BlockFilter, after: BlockPosition | None, limit: int
    ) -> Sequence[BlockedRequest]:
        table = moderation_blocks.c
        query = (
            select(moderation_blocks)
            .order_by(table.blocked_at.desc(), table.id.desc())
            .limit(limit)
        )
        if after is not None:
            query = query.where(tuple_(table.blocked_at, table.id) < (after.blocked_at, after.id))
        if wanted.channel is not None:
            query = query.where(table.channel == wanted.channel)
        if wanted.topic is not None:
            query = query.where(table.topic == wanted.topic)
        if wanted.since is not None:
            query = query.where(table.blocked_at >= wanted.since)
        if wanted.until is not None:
            query = query.where(table.blocked_at < wanted.until)
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return [
            BlockedRequest(
                id=row.id,
                channel=row.channel,
                topic=row.topic,
                level=row.level,
                score=float(row.score),
                threshold=float(row.threshold),
                provider_version=row.provider_version,
                blocked_at=row.blocked_at,
            )
            for row in rows
        ]
