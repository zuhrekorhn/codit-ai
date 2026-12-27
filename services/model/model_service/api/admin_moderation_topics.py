"""/v1/admin/moderation-topics uçları. Sözleşmesi contracts/openapi/model.yaml."""

from datetime import datetime
from typing import Literal

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from model_service.application.manage_moderation_topics import ManageModerationTopics

Channel = Literal["text", "image_input"]
Topic = Literal["sexual", "child_sexual", "violence", "self_harm", "hate"]
Level = Literal["low", "medium", "high", "fixed"]


class ModerationLevelBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    level: Level
    threshold: float
    caught: int
    total: int


class ModerationTopicBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    channel: Channel
    topic: Topic
    is_enabled: bool
    level: Level
    is_supported: bool
    levels: list[ModerationLevelBody]
    measured_at: datetime | None
    measured_with: str
    updated_at: datetime


class ModerationTopicListBody(BaseModel):
    items: list[ModerationTopicBody]


def admin_moderation_topics_router(topics: ManageModerationTopics) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/moderation-topics", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListModerationTopics")
    async def list_topics() -> ModerationTopicListBody:
        found = await topics.all()
        return ModerationTopicListBody(
            items=[ModerationTopicBody.model_validate(topic) for topic in found]
        )

    return router
