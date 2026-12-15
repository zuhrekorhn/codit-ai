"""Misafirin uçları: üye olmadan yazma, okuma ve durdurma (contracts/openapi/chat.yaml).

Hepsi X-Trial-Token ister. Misafir yalnızca kendi oturumunun, hesaba bağlanmamış sohbetlerini
görür (domain/owner.py).
"""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Query, Response
from fastapi.security import APIKeyHeader
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel

from chat_service.api.access import WorkspaceAccess
from chat_service.api.answer_streams import (
    RESPONSES,
    Events,
    IdempotencyKey,
    SendMessageBody,
    prepared,
    request_key,
    viewing,
)
from chat_service.api.bodies import MessageBody
from chat_service.api.conversations import ConversationBody
from chat_service.api.messages import (
    NOT_FOUND,
    MessageListBody,
    cancelled_message,
    message_page,
    message_problems,
)
from chat_service.application.cancel_answer import CancelAnswer
from chat_service.application.claim_conversations import ClaimConversations, NotYourTrialError
from chat_service.application.manage_conversations import ManageConversations
from chat_service.application.read_messages import ReadMessages
from chat_service.application.send_message import SendMessage
from chat_service.domain.conversation import ModelPreference
from chat_service.domain.owner import Guest
from chat_service.ports.trial_allowance import TrialTokens

CONVERSATIONS = "/v1/trial/conversations"
MESSAGES = CONVERSATIONS + "/{conversation_id}/messages"
MESSAGE = "/v1/trial/messages/{message_id}"
REGENERATE = MESSAGE + "/regenerate"
# Misafir model seçmez. Üye olunca sohbeti otomatik seçimle sürer.
AUTO = ModelPreference("auto", None)
# Liste sayfalanmaz. Günde bir mesajla 7 günde bu sayıya ulaşılmaz.
MAX_CONVERSATIONS = 100

_trial_token = APIKeyHeader(name="X-Trial-Token", scheme_name="trialToken", auto_error=False)


class TrialConversationsBody(BaseModel):
    items: list[ConversationBody]


class ClaimedConversationsBody(BaseModel):
    conversation_ids: list[uuid.UUID]


class GuestAccess:
    """İsteği gönderen misafiri token'ından tanır."""

    def __init__(self, tokens: TrialTokens) -> None:
        self._tokens = tokens

    async def __call__(self, token: Annotated[str | None, Depends(_trial_token)]) -> Guest:
        guest = None if token is None else await self._tokens.read(token)
        if guest is None:
            raise ProblemError(401, "unauthenticated")
        return guest


def trial_answers_router(send: SendMessage, read: ReadMessages, access: GuestAccess) -> APIRouter:
    router = APIRouter(tags=["trial"])
    CurrentGuest = Annotated[Guest, Depends(access)]  # noqa: N806 (tür takma adı)

    async def started_conversation(
        guest: CurrentGuest, body: SendMessageBody, idempotency_key: IdempotencyKey
    ) -> AsyncIterator[Events]:
        key = request_key(idempotency_key, CONVERSATIONS, [], body)
        starting = send.start_conversation(guest, body.to_content(), AUTO, key)
        async with viewing(await prepared(read, guest, starting)) as events:
            yield events

    async def sent_message(
        guest: CurrentGuest,
        conversation_id: uuid.UUID,
        body: SendMessageBody,
        idempotency_key: IdempotencyKey,
    ) -> AsyncIterator[Events]:
        key = request_key(idempotency_key, MESSAGES, [conversation_id], body)
        starting = send.add_message(guest, conversation_id, body.to_content(), key)
        async with viewing(await prepared(read, guest, starting)) as events:
            yield events

    async def retried_answer(
        guest: CurrentGuest, message_id: uuid.UUID, idempotency_key: IdempotencyKey
    ) -> AsyncIterator[Events]:
        key = request_key(idempotency_key, REGENERATE, [message_id], None)
        starting = send.regenerate(guest, message_id, key)
        async with viewing(await prepared(read, guest, starting)) as events:
            yield events

    @router.post(
        CONVERSATIONS,
        operation_id="startTrialConversation",
        response_class=EventSourceResponse,
        responses=RESPONSES,
    )
    async def start_conversation(
        events: Annotated[Events, Depends(started_conversation)],
    ) -> Events:
        async for event in events:
            yield event

    @router.post(
        MESSAGES,
        operation_id="sendTrialMessage",
        response_class=EventSourceResponse,
        responses=RESPONSES,
    )
    async def send_message(events: Annotated[Events, Depends(sent_message)]) -> Events:
        async for event in events:
            yield event

    @router.post(
        REGENERATE,
        operation_id="retryTrialAnswer",
        response_class=EventSourceResponse,
        responses=RESPONSES,
    )
    async def retry_answer(events: Annotated[Events, Depends(retried_answer)]) -> Events:
        async for event in events:
            yield event

    return router


def trial_messages_router(
    read: ReadMessages,
    cancel: CancelAnswer,
    conversations: ManageConversations,
    access: GuestAccess,
) -> APIRouter:
    router = APIRouter(tags=["trial"])
    CurrentGuest = Annotated[Guest, Depends(access)]  # noqa: N806 (tür takma adı)

    @router.get(CONVERSATIONS, operation_id="listTrialConversations")
    async def list_conversations(guest: CurrentGuest) -> TrialConversationsBody:
        page = await conversations.page(guest, after=None, limit=MAX_CONVERSATIONS)
        return TrialConversationsBody(items=[ConversationBody.of(item) for item in page.items])

    @router.get(MESSAGES, operation_id="listTrialMessages", responses=NOT_FOUND)
    async def list_messages(
        guest: CurrentGuest,
        conversation_id: uuid.UUID,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> MessageListBody:
        return await message_page(read, guest, conversation_id, limit=limit, cursor=cursor)

    @router.get(MESSAGE, operation_id="getTrialMessage", responses=NOT_FOUND)
    async def get_message(guest: CurrentGuest, message_id: uuid.UUID) -> MessageBody:
        with message_problems():
            return MessageBody.of(await read.one(guest, message_id))

    @router.post(
        MESSAGE + "/cancel",
        operation_id="cancelTrialMessage",
        status_code=202,
        responses=NOT_FOUND
        | {200: {"model": MessageBody, "description": "Cevap zaten bitmişti, son hali."}},
    )
    async def cancel_message(
        guest: CurrentGuest, message_id: uuid.UUID, response: Response
    ) -> MessageBody:
        return await cancelled_message(cancel, guest, message_id, response)

    return router


def claim_router(claim: ClaimConversations, access: GuestAccess) -> APIRouter:
    router = APIRouter(tags=["trial"])

    @router.post(
        "/v1/workspaces/{workspace_id}/conversations/claim",
        operation_id="claimTrialConversations",
        responses=NOT_FOUND,
    )
    async def claim_conversations(
        member: WorkspaceAccess, guest: Annotated[Guest, Depends(access)]
    ) -> ClaimedConversationsBody:
        try:
            return ClaimedConversationsBody(conversation_ids=await claim(guest, member))
        except NotYourTrialError:
            raise ProblemError(404, "not_found") from None

    return router
