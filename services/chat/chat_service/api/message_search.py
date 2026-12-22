"""Mesajların içinde arama ucu. Sözleşmesi contracts/openapi/chat.yaml."""

import uuid
from typing import Annotated, Self

from codit_platform.problems import ProblemError
from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from chat_service.api.access import WorkspaceAccess
from chat_service.application.search_messages import FoundMessage, SearchMessages
from chat_service.domain.history import Role
from chat_service.ports.search_limit import SearchLimitError


class SearchMessagesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=100)]


class SnippetPartBody(BaseModel):
    text: str
    is_match: bool


class FoundMessageBody(BaseModel):
    conversation_id: uuid.UUID
    title: str
    message_id: uuid.UUID
    seq: int
    role: Role
    snippet: list[SnippetPartBody]

    @classmethod
    def of(cls, found: FoundMessage) -> Self:
        return cls(
            conversation_id=found.conversation_id,
            title=found.title,
            message_id=found.message_id,
            seq=found.seq,
            role=found.role,
            snippet=[SnippetPartBody(text=p.text, is_match=p.is_match) for p in found.snippet],
        )


class MessageSearchBody(BaseModel):
    items: list[FoundMessageBody]
    has_more: bool
    is_partial: bool


def message_search_router(search: SearchMessages) -> APIRouter:
    router = APIRouter(prefix="/v1/workspaces/{workspace_id}/messages", tags=["messages"])

    # Aranan metin adrese ve oradan log'lara yazılmasın diye GET değil.
    @router.post("/search", operation_id="searchMessages")
    async def search_messages(
        access: WorkspaceAccess, body: SearchMessagesBody, request: Request
    ) -> MessageSearchBody:
        try:
            result = await search(access, body.query, request.is_disconnected)
        except SearchLimitError as error:
            headers = {"Retry-After": str(error.retry_after)}
            raise ProblemError(429, "rate_limited", headers=headers) from None
        return MessageSearchBody(
            items=[FoundMessageBody.of(found) for found in result.items],
            has_more=result.has_more,
            is_partial=result.is_partial,
        )

    return router
