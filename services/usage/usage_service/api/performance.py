"""Cevap süresi ve hata nedenleri ucu (contracts/openapi/usage.yaml)."""

import datetime
import uuid

from codit_platform.auth import current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from usage_service.api.date_range import ChosenDays
from usage_service.api.model_filter import ExcludedModels
from usage_service.application.measure_performance import MeasurePerformance
from usage_service.domain.performance import ReportTooSlowError


class _Body(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class _SpeedBody(_Body):
    measured_count: int
    p50_ms: int | None
    p95_ms: int | None


class _SourcesBody(_Body):
    chat: _SpeedBody
    media: _SpeedBody


class _DayBody(_SourcesBody):
    date: datetime.date


class _ModelBody(_SpeedBody):
    model_id: uuid.UUID


class _FailureBody(_Body):
    model_id: uuid.UUID | None
    error_code: str
    count: int


class UsagePerformanceBody(_Body):
    totals: _SourcesBody
    days: list[_DayBody]
    models: list[_ModelBody]
    failures: list[_FailureBody]
    cancelled_count: int


def performance_router(measure: MeasurePerformance) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/usage", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/performance", operation_id="adminGetUsagePerformance")
    async def get_performance(
        days: ChosenDays,
        without: ExcludedModels = [],  # noqa: B006
    ) -> UsagePerformanceBody:
        try:
            measured = await measure(days, without=without)
        except ReportTooSlowError:
            # 503 değil: aynı aralık yeniden denenirse yine bitmez.
            raise ProblemError(422, "range_too_slow") from None
        return UsagePerformanceBody.model_validate(measured)

    return router
