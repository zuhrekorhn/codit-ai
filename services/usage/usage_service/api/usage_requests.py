"""İstek kayıtları ucu (contracts/openapi/usage.yaml)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from codit_platform.auth import current_admin
from codit_platform.cursors import from_cursor, to_cursor
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from usage_service.api.date_range import ChosenDays
from usage_service.api.model_filter import ExcludedModels
from usage_service.application.list_requests import ListRequests
from usage_service.domain.usage_record import FinishReason, SelectionMode, Source, Status
from usage_service.domain.usage_request import ListPosition, Origin, RequestFilter

# Süzülebilen notlar. Kayıtta bunların dışında yeni bir not da olabilir.
CostNote = Literal[
    "counted_text", "hidden_thinking", "no_usage_reported", "failed_attempt", "cost_unknown"
]


class UsageRequestBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    occurred_at: datetime
    source: Source
    origin: Origin
    status: Status
    error_code: str | None
    finish_reason: FinishReason | None
    model_id: uuid.UUID | None
    requested_model_id: uuid.UUID | None
    fallback_from_model_id: uuid.UUID | None
    fallback_from_cost: int
    selection_mode: SelectionMode | None
    reasoning_effort: str | None
    latency_ms: int | None
    input_tokens: int | None
    cached_input_tokens: int | None
    cache_write_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    usage_estimated: bool
    cost: int
    platform_cost: int
    estimated_cost: int
    web_search_calls: int
    web_search_cost: int
    cost_notes: list[str]


class UsageRequestListBody(BaseModel):
    items: list[UsageRequestBody]
    next_cursor: str | None


def usage_requests_router(list_requests: ListRequests) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/usage", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/requests", operation_id="adminListUsageRequests")
    async def get_requests(
        days: ChosenDays,
        model_id: uuid.UUID | None = None,
        without: ExcludedModels = [],  # noqa: B006
        status: Status | None = None,
        origin: Annotated[list[Origin] | None, Query()] = None,
        run_name: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
        cost_note: CostNote | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> UsageRequestListBody:
        chosen = RequestFilter(
            days=days,
            model_id=model_id,
            without_models=without,
            status=status,
            origins=origin,
            run_name=run_name,
            cost_note=cost_note,
        )
        after = None if cursor is None else from_cursor("occurred", cursor, _position)
        page = await list_requests(chosen, after=after, limit=limit)
        return UsageRequestListBody(
            items=[UsageRequestBody.model_validate(item) for item in page.items],
            next_cursor=None if page.next_after is None else _to_cursor(page.next_after),
        )

    return router


def _to_cursor(position: ListPosition) -> str:
    return to_cursor("occurred", f"{position.occurred_at.isoformat()}|{position.id}")


def _position(value: str) -> ListPosition:
    occurred_at, _, id_ = value.partition("|")
    position = ListPosition(datetime.fromisoformat(occurred_at), uuid.UUID(id_))
    if position.occurred_at.tzinfo is None:
        raise ValueError
    return position
