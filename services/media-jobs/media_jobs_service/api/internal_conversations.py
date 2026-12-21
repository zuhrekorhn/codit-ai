"""chat'in günlük karşılaştırdığı görselli sohbetler.

Sözleşmesi contracts/openapi/media-jobs.yaml.
"""

import uuid
from typing import Annotated

from codit_platform.auth import calling_service
from codit_platform.cursors import from_cursor, to_cursor
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel

from media_jobs_service.application.list_conversations import ListMediaConversations
from media_jobs_service.ports.media_conversations import MediaConversation
from media_jobs_service.ports.unavailable import UnavailableError

_CURSOR = "conversation"


class ConversationBody(BaseModel):
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID


class ConversationListBody(BaseModel):
    items: list[ConversationBody]
    next_cursor: str | None


def internal_conversations_router(list_conversations: ListMediaConversations) -> APIRouter:
    router = APIRouter(
        prefix="/internal/conversations",
        tags=["conversations"],
        dependencies=[Depends(calling_service("chat"))],
    )

    @router.get("", operation_id="listConversationsWithMedia")
    async def list_with_media(
        created_before: AwareDatetime,
        limit: Annotated[int, Query(ge=1, le=500)] = 500,
        cursor: str | None = None,
    ) -> ConversationListBody:
        after = None if cursor is None else from_cursor(_CURSOR, cursor, _position)
        try:
            page = await list_conversations(created_before, after=after, limit=limit)
        except UnavailableError:
            raise ProblemError(503, "service_unavailable") from None
        return ConversationListBody(
            items=[
                ConversationBody(conversation_id=i.conversation_id, workspace_id=i.workspace_id)
                for i in page.items
            ],
            next_cursor=None if page.next_after is None else _to_cursor(page.next_after),
        )

    return router


def _to_cursor(position: MediaConversation) -> str:
    return to_cursor(_CURSOR, f"{position.conversation_id}|{position.workspace_id}")


def _position(value: str) -> MediaConversation:
    conversation_id, _, workspace_id = value.partition("|")
    return MediaConversation(uuid.UUID(conversation_id), uuid.UUID(workspace_id))
