"""Uçların ortak gövdeleri (contracts/openapi/chat.yaml)."""

import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel

from chat_service.domain.completion import FinishReason
from chat_service.domain.content import WebSearch
from chat_service.domain.history import MessageStatus, Role
from chat_service.domain.message import Rating, StoredMessage


class TextPartBody(BaseModel):
    type: Literal["text"]
    text: str


class ImageOptionsBody(BaseModel):
    aspect: Literal["square", "landscape", "portrait", "wide", "tall"]
    quality: Literal["low", "medium"]


class ImageSizeBody(BaseModel):
    width: int
    height: int


class MessageFileBody(BaseModel):
    file_id: uuid.UUID


class WebSourceBody(BaseModel):
    url: str
    title: str


class WebSearchBody(BaseModel):
    sources: list[WebSourceBody]

    @classmethod
    def of(cls, search: WebSearch | None) -> Self | None:
        if search is None:
            return None
        return cls(sources=[WebSourceBody(url=s.url, title=s.title) for s in search.sources])


class MessageBody(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    seq: int
    variant: int
    variant_count: int
    role: Role
    kind: Literal["text", "image"]
    image: ImageOptionsBody | None
    requested_size: ImageSizeBody | None
    files: list[MessageFileBody]
    is_resized: bool
    status: MessageStatus
    finish_reason: FinishReason | None
    error_code: str | None
    model_id: uuid.UUID | None
    rating: Rating | None
    is_reported: bool
    content: list[TextPartBody] | None
    web_search: WebSearchBody | None
    created_at: datetime
    completed_at: datetime | None

    @classmethod
    def of(cls, message: StoredMessage) -> Self:
        finished = message.status in ("completed", "cancelled")
        # Görsel cevabının içeriği çizilen tariftir, kullanıcıya gösterilmez (ADR 0018).
        size = None if message.image is None else message.image.size
        is_drawing = message.role == "assistant" and message.image is not None
        return cls(
            id=message.id,
            conversation_id=message.conversation_id,
            seq=message.seq,
            variant=message.variant,
            variant_count=message.variant_count,
            role=message.role,
            kind="text" if message.image is None else "image",
            image=None
            if message.image is None
            else ImageOptionsBody(aspect=message.image.aspect, quality=message.image.quality),
            requested_size=None
            if size is None
            else ImageSizeBody(width=size.width, height=size.height),
            files=[MessageFileBody(file_id=file_id) for file_id in message.file_ids],
            is_resized=message.is_resized,
            status=message.status,
            finish_reason=message.finish_reason,
            error_code=message.error_code,
            model_id=message.model_id,
            rating=message.rating,
            is_reported=message.is_reported,
            content=[TextPartBody(type="text", text=part.text) for part in message.content]
            if finished and not is_drawing
            else None,
            web_search=WebSearchBody.of(message.web_search),
            created_at=message.created_at,
            completed_at=message.completed_at,
        )
