"""Sohbetleri listeleme, okuma, değiştirme ve silme uçları (contracts/openapi/chat.yaml)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from codit_platform.cursors import from_cursor, to_cursor
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from chat_service.api.access import WorkspaceAccess
from chat_service.application.manage_conversations import ManageConversations
from chat_service.domain.conversation import (
    Conversation,
    ConversationChange,
    ConversationNotFoundError,
    ListPosition,
    ModelRequiredError,
)
from chat_service.ports.search_limit import SearchLimitError

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Sohbet yok."}}


class ConversationBody(BaseModel):
    id: uuid.UUID
    title: str
    selection_mode: Literal["auto", "manual"]
    selected_model_id: uuid.UUID | None
    web_search: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, conversation: Conversation) -> Self:
        return cls(
            id=conversation.id,
            title=conversation.title,
            selection_mode=conversation.preference.mode,
            selected_model_id=conversation.preference.model_id,
            web_search=conversation.preference.web_search,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )


class ConversationListBody(BaseModel):
    items: list[ConversationBody]
    next_cursor: str | None


class SearchConversationsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class ConversationSearchBody(BaseModel):
    items: list[ConversationBody]
    has_more: bool


class UpdateConversationBody(BaseModel):
    """Yalnızca gönderilen alanlar değişir. Varsayılan değerler kullanılmaz."""

    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ] = ""
    selection_mode: Literal["auto", "manual"] = "auto"
    selected_model_id: uuid.UUID | None = None
    web_search: bool = True

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if not self.model_fields_set:
            raise ValueError
        return self

    def to_change(self) -> ConversationChange:
        sent = self.model_fields_set
        return ConversationChange(
            title=self.title if "title" in sent else None,
            mode=self.selection_mode if "selection_mode" in sent else None,
            model_id=self.selected_model_id,
            clears_model="selected_model_id" in sent and self.selected_model_id is None,
            web_search=self.web_search if "web_search" in sent else None,
        )


def conversations_router(conversations: ManageConversations) -> APIRouter:
    router = APIRouter(prefix="/v1/workspaces/{workspace_id}/conversations", tags=["conversations"])

    @router.get("", operation_id="listConversations", responses=NOT_FOUND)
    async def list_conversations(
        access: WorkspaceAccess,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> ConversationListBody:
        after = None if cursor is None else from_cursor("updated", cursor, _position)
        page = await conversations.page(access, after=after, limit=limit)
        return ConversationListBody(
            items=[ConversationBody.of(conversation) for conversation in page.items],
            next_cursor=None if page.next_after is None else _to_cursor(page.next_after),
        )

    # Aranan metin adrese ve oradan log'lara yazılmasın diye GET değil.
    @router.post("/search", operation_id="searchConversations", responses=NOT_FOUND)
    async def search_conversations(
        access: WorkspaceAccess, body: SearchConversationsBody
    ) -> ConversationSearchBody:
        with _problems():
            result = await conversations.search(access, body.query)
        return ConversationSearchBody(
            items=[ConversationBody.of(conversation) for conversation in result.items],
            has_more=result.has_more,
        )

    @router.get("/{conversation_id}", operation_id="getConversation", responses=NOT_FOUND)
    async def get_conversation(
        access: WorkspaceAccess, conversation_id: uuid.UUID
    ) -> ConversationBody:
        with _problems():
            conversation = await conversations.one(access, conversation_id)
        return ConversationBody.of(conversation)

    @router.patch("/{conversation_id}", operation_id="updateConversation", responses=NOT_FOUND)
    async def update_conversation(
        access: WorkspaceAccess, conversation_id: uuid.UUID, body: UpdateConversationBody
    ) -> ConversationBody:
        with _problems():
            conversation = await conversations.change(access, conversation_id, body.to_change())
        return ConversationBody.of(conversation)

    @router.delete(
        "/{conversation_id}",
        operation_id="deleteConversation",
        status_code=204,
        responses=NOT_FOUND,
    )
    async def delete_conversation(access: WorkspaceAccess, conversation_id: uuid.UUID) -> None:
        with _problems():
            await conversations.delete(access, conversation_id)

    return router


@contextmanager
def _problems() -> Iterator[None]:
    try:
        yield
    except ConversationNotFoundError:
        raise ProblemError(404, "not_found") from None
    except ModelRequiredError:
        raise ProblemError(422, "model_required") from None
    except SearchLimitError as error:
        headers = {"Retry-After": str(error.retry_after)}
        raise ProblemError(429, "rate_limited", headers=headers) from None


def _to_cursor(position: ListPosition) -> str:
    return to_cursor("updated", f"{position.updated_at.isoformat()}|{position.id}")


def _position(value: str) -> ListPosition:
    updated_at, _, id_ = value.partition("|")
    position = ListPosition(datetime.fromisoformat(updated_at), uuid.UUID(id_))
    if position.updated_at.tzinfo is None:
        raise ValueError
    return position
