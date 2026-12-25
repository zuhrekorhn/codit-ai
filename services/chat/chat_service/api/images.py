"""Üyenin görsel isteği uçları (contracts/openapi/chat.yaml, startImageConversation ve
sendImageMessage).

Görsel akmaz. Uç bekleyen cevabı 201 ile döner, arayüz mesajı okuyarak sonucunu bekler.
"""

import uuid
from collections.abc import Awaitable, Iterator
from contextlib import contextmanager, suppress
from typing import Annotated, Any

from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import ConfigDict

from chat_service.api.access import consented_access
from chat_service.api.answer_streams import (
    IdempotencyKey,
    SendMessageBody,
    answer_problems,
    request_key,
)
from chat_service.api.bodies import ImageOptionsBody, MessageBody
from chat_service.application.read_messages import MessageNotFoundError, ReadMessages
from chat_service.application.resize_image import NothingToResizeError, ResizeImage
from chat_service.application.send_image import SendImage
from chat_service.application.send_message import RequestReplayedError
from chat_service.domain.image import ImageOptions
from chat_service.domain.owner import Member
from chat_service.domain.requested_size import UnsupportedImageSizeError
from chat_service.ports.image_jobs import ImageModelNotAvailableError
from chat_service.ports.media_conversations import MediaJobsUnavailableError

IMAGE_CONVERSATIONS = "/v1/workspaces/{workspace_id}/conversations/images"
IMAGE_MESSAGES = "/v1/workspaces/{workspace_id}/conversations/{conversation_id}/images"
REPLAY: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Aynı istek daha önce geldi, mesajın o anki hali.",
        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/MessageBody"}}},
    }
}


class ImageRequestBody(SendMessageBody):
    model_config = ConfigDict(extra="forbid")

    # Sınırlar kullanım senaryosunda denetlenir, metin sohbetindeki hata kodlarıyla döner.
    image: ImageOptionsBody

    def options(self) -> ImageOptions:
        return ImageOptions(self.image.aspect, self.image.quality)


@contextmanager
def _problems() -> Iterator[None]:
    with answer_problems():
        try:
            yield
        except ImageModelNotAvailableError:
            raise ProblemError(422, "model_not_available") from None
        except UnsupportedImageSizeError:
            raise ProblemError(422, "image_size_not_supported") from None
        except MediaJobsUnavailableError:
            raise ProblemError(503, "service_unavailable") from None


async def image_answer(
    read: ReadMessages, owner: Member, sending: Awaitable[uuid.UUID]
) -> tuple[MessageBody, int]:
    """Bekleyen görsel cevabı ve durum kodu: yeni istekte 201, tekrar gelen istekte 200.

    Tekrar gelen istek görsel beklese de mesajı alır, arayüz onu okuyarak bekler.
    """
    status = 201
    try:
        with _problems():
            answer_id = await sending
    except RequestReplayedError as error:
        answer_id, status = error.answer_id, 200
    try:
        message = await read.one(owner, answer_id)
    except MessageNotFoundError:
        # İlk istekten sonra sohbet silinmiş.
        raise ProblemError(404, "not_found") from None
    return MessageBody.of(message), status


def images_router(
    send: SendImage, resize: ResizeImage, read: ReadMessages, required_consents: frozenset[str]
) -> APIRouter:
    router = APIRouter(tags=["messages"])
    ConsentedAccess = Annotated[Member, Depends(consented_access(required_consents))]  # noqa: N806

    async def answered(access: Member, sending: Awaitable[uuid.UUID]) -> JSONResponse:
        body, status = await image_answer(read, access, sending)
        return JSONResponse(body.model_dump(mode="json"), status_code=status)

    @router.post(
        IMAGE_CONVERSATIONS,
        operation_id="startImageConversation",
        status_code=201,
        response_model=MessageBody,
        responses=REPLAY,
    )
    async def start_image_conversation(
        access: ConsentedAccess, body: ImageRequestBody, idempotency_key: IdempotencyKey
    ) -> JSONResponse:
        key = request_key(idempotency_key, IMAGE_CONVERSATIONS, [access.workspace_id], body)
        return await answered(
            access, send.start_conversation(access, body.to_content(), body.options(), key)
        )

    @router.post(
        IMAGE_MESSAGES,
        operation_id="sendImageMessage",
        status_code=201,
        response_model=MessageBody,
        responses=REPLAY,
    )
    async def send_image_message(
        access: ConsentedAccess,
        conversation_id: uuid.UUID,
        body: ImageRequestBody,
        idempotency_key: IdempotencyKey,
    ) -> JSONResponse:
        ids = [access.workspace_id, conversation_id]
        key = request_key(idempotency_key, IMAGE_MESSAGES, ids, body)
        with suppress(NothingToResizeError):
            return await answered(access, resize(access, conversation_id, body.to_content(), key))
        return await answered(
            access,
            send.add_message(access, conversation_id, body.to_content(), body.options(), key),
        )

    return router
