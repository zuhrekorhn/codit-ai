"""Sohbetin doluluğu ve özeti (contracts/openapi/chat.yaml, ConversationContext)."""

import uuid
from typing import Annotated, Literal

from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict

from chat_service.api.access import WorkspaceAccess, consented_access
from chat_service.api.answer_streams import answer_problems
from chat_service.application.conversation_context import (
    ConversationContext,
    NoSummaryError,
    NothingToSummarizeError,
)
from chat_service.domain.owner import Member
from chat_service.ports.summarizer import SummaryUnavailableError


class ContextBody(BaseModel):
    model_config = ConfigDict(from_attributes=True, title="ConversationContext")

    enabled: bool
    fullness_percent: int
    state: Literal["idle", "summarizing"]
    can_summarize: bool
    summarized_until_seq: int | None


class SummaryTextBody(BaseModel):
    text: str


# Kapalıyken arayüz halkayı göstermez, sohbete bakmaya gerek yoktur.
_DISABLED = ContextBody(
    enabled=False,
    fullness_percent=0,
    state="idle",
    can_summarize=False,
    summarized_until_seq=None,
)


def context_router(context: ConversationContext, required_consents: frozenset[str]) -> APIRouter:
    router = APIRouter(
        prefix="/v1/workspaces/{workspace_id}/conversations/{conversation_id}/context",
        tags=["conversations"],
    )
    consented = consented_access(required_consents)

    @router.get("", operation_id="getConversationContext")
    async def read(access: WorkspaceAccess, conversation_id: uuid.UUID) -> ContextBody:
        if not context.enabled:
            return _DISABLED
        with answer_problems():
            view = await context.view(access, conversation_id)
        return ContextBody(
            enabled=True,
            fullness_percent=view.fullness_percent,
            state=view.state,
            can_summarize=view.can_summarize,
            summarized_until_seq=view.summarized_until_seq,
        )

    @router.get("/summary", operation_id="getConversationSummary")
    async def read_summary(access: WorkspaceAccess, conversation_id: uuid.UUID) -> SummaryTextBody:
        try:
            with answer_problems():
                return SummaryTextBody(text=await context.text(access, conversation_id))
        except NoSummaryError:
            raise ProblemError(404, "not_found") from None

    @router.post("/summary", operation_id="summarizeConversationNow", status_code=202)
    async def summarize(
        access: Annotated[Member, Depends(consented)], conversation_id: uuid.UUID
    ) -> Response:
        try:
            with answer_problems():
                await context.summarize(access, conversation_id)
        except NothingToSummarizeError:
            raise ProblemError(409, "nothing_to_summarize") from None
        except SummaryUnavailableError:
            raise ProblemError(503, "service_unavailable") from None
        return Response(status_code=202)

    return router
