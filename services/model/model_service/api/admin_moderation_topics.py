"""/v1/admin/moderation-topics uçları. Sözleşmesi contracts/openapi/model.yaml."""

from datetime import datetime
from typing import Any, Literal

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from model_service.api.admin_common import CurrentActor, problems
from model_service.application.manage_moderation_topics import ManageModerationTopics

NO_TOPIC: dict[int | str, dict[str, Any]] = {404: {"description": "Bu kanalda bu konu yok."}}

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


class PatchTopicBody(BaseModel):
    """Yalnızca gönderilen alanlar değişir. `fixed` kademesi buradan seçilemez."""

    is_enabled: bool | None = None
    level: Literal["low", "medium", "high"] | None = None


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

    @router.patch(
        "/{channel}/{topic}", operation_id="adminUpdateModerationTopic", responses=NO_TOPIC
    )
    async def update_topic(
        actor: CurrentActor, channel: Channel, topic: Topic, body: PatchTopicBody
    ) -> ModerationTopicBody:
        with problems():
            changed = await topics.update(actor, channel, topic, body.is_enabled, body.level)
        return ModerationTopicBody.model_validate(changed)

    return router
