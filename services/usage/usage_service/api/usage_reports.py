"""Yöneticinin kullanım raporları (contracts/openapi/usage.yaml)."""

import datetime
import uuid

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from usage_service.api.date_range import ChosenDays
from usage_service.api.model_filter import ExcludedModels
from usage_service.application.summarize_usage import SummarizeUsage


class _TotalsBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    request_count: int
    failed_count: int
    admin_count: int
    media_count: int
    input_tokens: int
    output_tokens: int
    total_cost: int
    platform_cost: int
    estimated_cost: int
    admin_cost: int
    unknown_cost_count: int
    web_search_calls: int
    web_search_cost: int
    cacheable_input_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    cache_saving: int


class _DayBody(_TotalsBody):
    date: datetime.date


class _ModelBody(_TotalsBody):
    model_id: uuid.UUID | None


class UsageSummaryBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    totals: _TotalsBody
    days: list[_DayBody]
    models: list[_ModelBody]
    last_record_at: datetime.datetime | None


def usage_reports_router(summarize: SummarizeUsage) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/usage", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/summary", operation_id="adminGetUsageSummary")
    async def get_summary(days: ChosenDays, without: ExcludedModels = []) -> UsageSummaryBody:  # noqa: B006
        return UsageSummaryBody.model_validate(await summarize(days, without=without))

    return router
