"""Mesajları okuma uçları. Sözleşmesi contracts/openapi/chat.yaml."""

import base64
import binascii
import uuid
from typing import Annotated, Any

from codit_platform.problems import ProblemError
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel

from chat_service.api.access import WorkspaceAccess
from chat_service.api.bodies import MessageBody
from chat_service.application.cancel_answer import CancelAnswer
from chat_service.application.read_messages import MessageNotFoundError, ReadMessages
from chat_service.domain.conversation import ConversationNotFoundError

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Sohbet ya da mesaj yok."}}


class MessageListBody(BaseModel):
    items: list[MessageBody]
    next_cursor: str | None


def messages_router(read: ReadMessages, cancel: CancelAnswer) -> APIRouter:
    router = APIRouter(prefix="/v1/workspaces/{workspace_id}", tags=["messages"])

    @router.get(
        "/conversations/{conversation_id}/messages",
        operation_id="listMessages",
        responses=NOT_FOUND,
    )
    async def list_messages(
        access: WorkspaceAccess,
        conversation_id: uuid.UUID,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
        seq: Annotated[int | None, Query(ge=1)] = None,
    ) -> MessageListBody:
        try:
            if seq is not None:
                page = await read.versions(access.workspace_id, conversation_id, seq)
            else:
                before_seq = None if cursor is None else _from_cursor(cursor)
                page = await read.page(
                    access.workspace_id, conversation_id, before_seq=before_seq, limit=limit
                )
        except ConversationNotFoundError:
            raise ProblemError(404, "not_found") from None
        return MessageListBody(
            items=[MessageBody.of(message) for message in page.items],
            next_cursor=None if page.next_before_seq is None else _to_cursor(page.next_before_seq),
        )

    @router.get("/messages/{message_id}", operation_id="getMessage", responses=NOT_FOUND)
    async def get_message(access: WorkspaceAccess, message_id: uuid.UUID) -> MessageBody:
        try:
            return MessageBody.of(await read.one(access.workspace_id, message_id))
        except MessageNotFoundError:
            raise ProblemError(404, "not_found") from None

    @router.post(
        "/messages/{message_id}/cancel",
        operation_id="cancelMessage",
        status_code=202,
        responses=NOT_FOUND
        | {200: {"model": MessageBody, "description": "Cevap zaten bitmişti, son hali."}},
    )
    async def cancel_message(
        access: WorkspaceAccess, message_id: uuid.UUID, response: Response
    ) -> MessageBody:
        try:
            message = await cancel(access.workspace_id, message_id)
        except MessageNotFoundError:
            raise ProblemError(404, "not_found") from None
        if not message.is_open:
            response.status_code = 200
        return MessageBody.of(message)

    return router


# İmleç istemci için anlamsız bir metindir (contracts/openapi/README.md, 4. bölüm).
def _to_cursor(before_seq: int) -> str:
    return base64.urlsafe_b64encode(f"seq:{before_seq}".encode()).decode()


def _from_cursor(cursor: str) -> int:
    try:
        name, _, value = base64.urlsafe_b64decode(cursor.encode()).decode().partition(":")
        # Sütun int4. Daha büyük bir sayı veritabanında hata verirdi.
        if name == "seq" and value.isascii() and value.isdigit() and 0 < int(value) < 2**31:
            return int(value)
    except (binascii.Error, ValueError):
        pass
    errors = [{"field": "cursor", "code": "invalid"}]
    raise ProblemError(422, "validation_failed", extra={"errors": errors})
