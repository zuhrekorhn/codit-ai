"""/v1/admin/moderation-blocks ucu. Sözleşmesi contracts/openapi/model.yaml."""

from datetime import datetime
from typing import Annotated

from codit_platform.auth import current_admin
from codit_platform.cursors import from_cursor, to_cursor
from codit_platform.day_range import DayRange, day_range
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from model_service.api.admin_moderation_topics import Channel, Level, Topic
from model_service.application.browse_moderation_blocks import BrowseModerationBlocks
from model_service.domain.moderation_block import BlockFilter, BlockPosition

# Kimlik sütununun (bigint) alabildiği en büyük değer. Daha büyüğü veritabanında hata verirdi.
MAX_ID = 2**63 - 1


class ModerationBlockBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel: Channel
    topic: Topic
    level: Level
    score: float
    threshold: float
    provider_version: str
    blocked_at: datetime


class ModerationBlockListBody(BaseModel):
    items: list[ModerationBlockBody]
    next_cursor: str | None


def admin_moderation_blocks_router(blocks: BrowseModerationBlocks) -> APIRouter:
    router = APIRouter(tags=["admin"], dependencies=[Depends(current_admin)])

    @router.get("/v1/admin/moderation-blocks", operation_id="adminListModerationBlocks")
    async def list_blocks(
        days: Annotated[DayRange, Depends(day_range)],
        channel: Channel | None = None,
        topic: Topic | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> ModerationBlockListBody:
        after = None if cursor is None else from_cursor("blocked", cursor, _position)
        wanted = BlockFilter(channel, topic, days.since, days.until)
        page = await blocks.page(wanted, after=after, limit=limit)
        return ModerationBlockListBody(
            items=[ModerationBlockBody.model_validate(item) for item in page.items],
            next_cursor=None if page.next is None else _cursor(page.next),
        )

    return router


def _cursor(position: BlockPosition) -> str:
    return to_cursor("blocked", f"{position.blocked_at.isoformat()}|{position.id}")


def _position(value: str) -> BlockPosition:
    blocked_at, _, id_ = value.partition("|")
    position = BlockPosition(datetime.fromisoformat(blocked_at), int(id_))
    if position.blocked_at.tzinfo is None or not 0 < position.id <= MAX_ID:
        raise ValueError
    return position
