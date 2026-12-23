"""Denemelerin dökümü ucu (contracts/openapi/usage.yaml)."""

from datetime import datetime

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from usage_service.api.date_range import ChosenDays
from usage_service.api.model_filter import ExcludedModels
from usage_service.application.list_trial_usage import ListTrialUsage
from usage_service.domain.usage_request import Origin


class TrialUsageBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    origin: Origin
    run_name: str | None
    request_count: int
    failed_count: int
    unknown_cost_count: int
    input_tokens: int
    output_tokens: int
    total_cost: int
    first_at: datetime
    last_at: datetime


class TrialUsageListBody(BaseModel):
    items: list[TrialUsageBody]


def trial_usage_router(list_usage: ListTrialUsage) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/usage", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/trials", operation_id="adminListTrialUsage")
    async def get_trials(
        days: ChosenDays,
        without: ExcludedModels = [],  # noqa: B006
    ) -> TrialUsageListBody:
        found = await list_usage(days, without=without)
        return TrialUsageListBody(items=[TrialUsageBody.model_validate(item) for item in found])

    return router
