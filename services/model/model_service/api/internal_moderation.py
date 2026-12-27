"""/internal/moderation-checks ucu, chat ve media-jobs çağırır. Sözleşmesi model.yaml."""

import base64
import binascii
from typing import Literal

from codit_platform.auth import calling_service
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator

from model_service.application.check_moderation import CheckModeration
from model_service.domain.moderation_decision import ModerationDecision
from model_service.domain.moderation_input import ModerationImage

MAX_TEXT_CHARACTERS = 100_000
MAX_IMAGES = 5

Channel = Literal["text", "image_input"]
Topic = Literal["sexual", "child_sexual", "violence", "self_harm", "hate"]
ContentType = Literal["image/png", "image/jpeg", "image/webp"]


class ModerationImageBody(BaseModel):
    content_type: ContentType
    data: str

    @field_validator("data")
    @classmethod
    def _base64(cls, value: str) -> str:
        try:
            base64.b64decode(value, validate=True)
        except binascii.Error:
            raise ValueError("data base64 olmalı") from None
        return value

    def to_domain(self) -> ModerationImage:
        return ModerationImage(self.content_type, base64.b64decode(self.data, validate=True))


class ModerationCheckBody(BaseModel):
    channel: Channel
    text: str | None = Field(default=None, max_length=MAX_TEXT_CHARACTERS)
    images: list[ModerationImageBody] = Field(default_factory=list, max_length=MAX_IMAGES)


class ModerationDecisionBody(BaseModel):
    is_allowed: bool
    topic: Topic | None
    checked_topics: list[Topic]
    provider_version: str

    @classmethod
    def of(cls, decision: ModerationDecision) -> "ModerationDecisionBody":
        return cls(
            is_allowed=decision.is_allowed,
            topic=decision.topic,
            checked_topics=list(decision.checked_topics),
            provider_version=decision.provider_version,
        )


def internal_moderation_router(check: CheckModeration) -> APIRouter:
    router = APIRouter(
        prefix="/internal/moderation-checks",
        tags=["moderation"],
        dependencies=[Depends(calling_service("chat", "media-jobs"))],
    )

    @router.post("", operation_id="checkModeration")
    async def check_content(body: ModerationCheckBody) -> ModerationDecisionBody:
        if body.text is None and not body.images:
            errors = [{"field": "text", "code": "required"}]
            raise ProblemError(422, "validation_failed", extra={"errors": errors})
        images = [image.to_domain() for image in body.images]
        return ModerationDecisionBody.of(await check(body.channel, body.text, images))

    return router
