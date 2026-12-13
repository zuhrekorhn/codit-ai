"""Sohbet listesi ve tek sohbet uçları. Sözleşmesi contracts/openapi/chat.yaml."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from codit_platform.problems import ProblemError
from fastapi import APIRouter, Query
from pydantic import BaseModel

from chat_service.api.access import WorkspaceAccess
from chat_service.api.cursors import from_cursor, to_cursor
from chat_service.application.manage_conversations import ManageConversations
from chat_service.domain.conversation import (
    Conversation,
    ConversationNotFoundError,
    ListPosition,
)

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Sohbet yok."}}


class ConversationBody(BaseModel):
    id: uuid.UUID
    title: str
    selection_mode: Literal["auto", "manual"]
    selected_model_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, conversation: Conversation) -> Self:
        return cls(
            id=conversation.id,
            title=conversation.title,
            selection_mode=conversation.preference.mode,
            selected_model_id=conversation.preference.model_id,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )


class ConversationListBody(BaseModel):
    items: list[ConversationBody]
    next_cursor: str | None


def conversations_router(conversations: ManageConversations) -> APIRouter:
    router = APIRouter(prefix="/v1/workspaces/{workspace_id}/conversations", tags=["conversations"])

    @router.get("", operation_id="listConversations", responses=NOT_FOUND)
    async def list_conversations(
        access: WorkspaceAccess,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> ConversationListBody:
        after = None if cursor is None else from_cursor("updated", cursor, _position)
        page = await conversations.page(access.workspace_id, after=after, limit=limit)
        return ConversationListBody(
            items=[ConversationBody.of(conversation) for conversation in page.items],
            next_cursor=None if page.next_after is None else _to_cursor(page.next_after),
        )

    @router.get("/{conversation_id}", operation_id="getConversation", responses=NOT_FOUND)
    async def get_conversation(
        access: WorkspaceAccess, conversation_id: uuid.UUID
    ) -> ConversationBody:
        try:
            return ConversationBody.of(
                await conversations.one(access.workspace_id, conversation_id)
            )
        except ConversationNotFoundError:
            raise ProblemError(404, "not_found") from None

    return router


def _to_cursor(position: ListPosition) -> str:
    return to_cursor("updated", f"{position.updated_at.isoformat()}|{position.id}")


def _position(value: str) -> ListPosition:
    updated_at, _, id_ = value.partition("|")
    position = ListPosition(datetime.fromisoformat(updated_at), uuid.UUID(id_))
    if position.updated_at.tzinfo is None:
        raise ValueError
    return position
