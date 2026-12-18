"""Yöneticinin kullanım raporları (contracts/openapi/usage.yaml)."""

import datetime
import uuid
from typing import Annotated

from codit_platform.auth import current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from usage_service.application.summarize_usage import SummarizeUsage
from usage_service.domain.date_range import DateRange, InvalidDateRangeError


def _date_range(
    first: Annotated[datetime.date, Query(alias="from")],
    last: Annotated[datetime.date, Query(alias="to")],
) -> DateRange:
    try:
        return DateRange(first, last)
    except InvalidDateRangeError:
        errors = [{"field": "from", "code": "invalid"}]
        raise ProblemError(422, "validation_failed", extra={"errors": errors}) from None


class _TotalsBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    request_count: int
    failed_count: int
    admin_count: int
    input_tokens: int
    output_tokens: int
    total_cost: int
    platform_cost: int
    estimated_cost: int
    admin_cost: int
    unknown_cost_count: int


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
    async def get_summary(days: Annotated[DateRange, Depends(_date_range)]) -> UsageSummaryBody:
        return UsageSummaryBody.model_validate(await summarize(days))

    return router
