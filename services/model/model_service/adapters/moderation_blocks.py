"""Engellenen isteklerin PostgreSQL'deki hali (ports/moderation_blocks.py)."""

import logging

from sqlalchemy import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.tables import moderation_blocks
from model_service.domain.moderation_decision import ModerationDecision

logger = logging.getLogger(__name__)


class SqlModerationBlocks:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def write(self, channel: str, decision: ModerationDecision) -> None:
        if decision.topic is None or decision.level is None or decision.score is None:
            return
        row = {
            "channel": channel,
            "topic": decision.topic,
            "level": decision.level,
            # Sütun üç basamak tutuyor, sağlayıcının verdiği uzun ondalığı oraya yuvarlıyorum.
            "score": round(decision.score, 3),
            "provider_version": decision.provider_version,
        }
        try:
            async with self._engine.begin() as connection:
                await connection.execute(insert(moderation_blocks).values(**row))
        except SQLAlchemyError:
            # Kaydın tutulamaması isteğin geçmesine yol açmamalı, karar zaten verildi. Log'a
            # isteğin metni yazılmaz.
            logger.warning("moderation.block_not_saved", extra={"channel": channel})
