"""Üyenin sohbet açma, mesaj gönderme ve yeniden üretme uçları (contracts/openapi/chat.yaml).

Cevap SSE ile akar. Mesaj görsel istiyorsa akış yerine bekleyen görsel mesajı döner (ADR 0018).
"""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from typing import Annotated, Any, Literal

from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse

from chat_service.api.access import consented_access
from chat_service.api.answer_streams import (
    RESPONSES,
    Events,
    IdempotencyKey,
    MemberMessageBody,
    answer_problems,
    prepared,
    ready_answer,
    request_key,
    viewing,
)
from chat_service.api.images import image_answer
from chat_service.application.read_messages import ReadMessages
from chat_service.application.resize_image import NothingToResizeError, ResizeImage
from chat_service.application.send_image import SendImage
from chat_service.application.send_message import ImageRequestedError, SendMessage
from chat_service.domain.conversation import ModelPreference
from chat_service.domain.owner import Member

CONVERSATIONS = "/v1/workspaces/{workspace_id}/conversations"
MESSAGES = CONVERSATIONS + "/{conversation_id}/messages"
REGENERATE = "/v1/workspaces/{workspace_id}/messages/{message_id}/regenerate"
IMAGE_ANSWER: dict[int | str, dict[str, Any]] = {
    201: {
        "description": "Cevap bir görsel ve oluşturuluyor. Akış yerine bekleyen mesaj döner.",
        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/MessageBody"}}},
    }
}


class StartConversationBody(MemberMessageBody):
    selection_mode: Literal["auto", "manual"] = "auto"
    selected_model_id: uuid.UUID | None = None
    web_search: bool = True

    def preference(self) -> ModelPreference:
        if (self.selection_mode == "manual") != (self.selected_model_id is not None):
            raise ProblemError(422, "model_required")
        return ModelPreference(self.selection_mode, self.selected_model_id, self.web_search)


def answers_router(
    send: SendMessage,
    send_image: SendImage,
    resize_image: ResizeImage,
    read: ReadMessages,
    required_consents: frozenset[str],
) -> APIRouter:
    router = APIRouter(tags=["messages"])
    consented = consented_access(required_consents)
    ConsentedAccess = Annotated[Member, Depends(consented)]  # noqa: N806 (tür takma adı)

    # Hazırlık bir bağımlılıkta yapılır, çünkü buradaki hata 200'den önce dönmelidir.
    async def started_conversation(
        access: ConsentedAccess, body: StartConversationBody, idempotency_key: IdempotencyKey
    ) -> AsyncIterator[Events]:
        key = request_key(idempotency_key, CONVERSATIONS, [access.workspace_id], body)
        content, preference = body.to_content(), body.preference()
        try:
            started = await prepared(
                read,
                access,
                send.start_conversation(access, content, preference, key, body.file_ids()),
            )
        except ImageRequestedError as wanted:
            sending = send_image.start_conversation(
                access, content, None, key, preference=preference, drawing=wanted.drawing
            )
            raise ready_answer(*await image_answer(read, access, sending)) from None
        async with viewing(started) as events:
            yield events

    async def sent_message(
        access: ConsentedAccess,
        conversation_id: uuid.UUID,
        body: MemberMessageBody,
        idempotency_key: IdempotencyKey,
    ) -> AsyncIterator[Events]:
        ids = [access.workspace_id, conversation_id]
        key = request_key(idempotency_key, MESSAGES, ids, body)
        content = body.to_content()
        if not body.file_ids():
            with suppress(NothingToResizeError):
                resizing = resize_image(access, conversation_id, content, key)
                raise ready_answer(*await image_answer(read, access, resizing))
        try:
            started = await prepared(
                read,
                access,
                send.add_message(access, conversation_id, content, key, body.file_ids()),
            )
        except ImageRequestedError as wanted:
            sending = send_image.add_message(
                access, conversation_id, content, None, key, drawing=wanted.drawing
            )
            raise ready_answer(*await image_answer(read, access, sending)) from None
        async with viewing(started) as events:
            yield events

    # 15 saniyede bir giden ": ping" satırını EventSourceResponse kendisi ekler.
    @router.post(
        CONVERSATIONS,
        operation_id="startConversation",
        response_class=EventSourceResponse,
        responses=RESPONSES | IMAGE_ANSWER,
    )
    async def start_conversation(
        events: Annotated[Events, Depends(started_conversation)],
    ) -> Events:
        async for event in events:
            yield event

    @router.post(
        MESSAGES,
        operation_id="sendMessage",
        response_class=EventSourceResponse,
        responses=RESPONSES | IMAGE_ANSWER,
    )
    async def send_message(events: Annotated[Events, Depends(sent_message)]) -> Events:
        async for event in events:
            yield event

    _add_regenerate(router, send, send_image, read, consented)
    return router


def _add_regenerate(
    router: APIRouter,
    send: SendMessage,
    send_image: SendImage,
    read: ReadMessages,
    consented: Callable[..., Awaitable[Member]],
) -> None:
    async def regenerated_message(
        access: Annotated[Member, Depends(consented)],
        message_id: uuid.UUID,
        idempotency_key: IdempotencyKey,
    ) -> AsyncIterator[Events]:
        key = request_key(idempotency_key, REGENERATE, [access.workspace_id, message_id], None)
        with answer_problems():
            is_image = (await read.one(access, message_id)).image is not None
        if is_image:
            # Görsel akmaz, yeni sürüm bekleyen mesaj olarak 201 ile döner.
            regenerating = send_image.regenerate(access, message_id, key)
            raise ready_answer(*await image_answer(read, access, regenerating))
        starting = send.regenerate(access, message_id, key)
        async with viewing(await prepared(read, access, starting)) as events:
            yield events

    @router.post(
        REGENERATE,
        operation_id="regenerateMessage",
        response_class=EventSourceResponse,
        responses=RESPONSES | IMAGE_ANSWER,
    )
    async def regenerate_message(
        events: Annotated[Events, Depends(regenerated_message)],
    ) -> Events:
        async for event in events:
            yield event
