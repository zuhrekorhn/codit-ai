"""Günlük harcama sınırlarının yönetici uçları. Sözleşmesi contracts/openapi/billing.yaml."""

from datetime import date, datetime
from typing import Annotated, Self

from codit_platform.auth import current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from billing_service.api.actor import CurrentActor
from billing_service.application.manage_spending import ManageSpending
from billing_service.domain.daily_spending import (
    DayStatus,
    LimitOrderError,
    SpendingLimits,
    Usage,
    day_end,
)

# strict: 1.0 ya da "1" sayı sayılmaz. En fazla 1.000 dolar.
LimitCost = Annotated[
    int, Field(strict=True, ge=0, le=100_000_000_000, json_schema_extra={"format": "int64"})
]
Cost = Annotated[int, Field(ge=0, json_schema_extra={"format": "int64"})]


class SpendingLimitsRequest(BaseModel):
    total_limit_cost: LimitCost
    free_limit_cost: LimitCost
    free_workspace_limit_cost: LimitCost


class SpendingLimitBody(BaseModel):
    limit_cost: LimitCost
    spent_cost: Cost
    reserved_cost: Cost

    @classmethod
    def of(cls, limit: int, usage: Usage) -> Self:
        return cls(limit_cost=limit, spent_cost=usage.spent, reserved_cost=usage.reserved)


class SpendingLimitsBody(BaseModel):
    day: date
    resets_at: datetime
    total: SpendingLimitBody
    free: SpendingLimitBody
    free_guest_spent_cost: Cost
    free_workspace_limit_cost: LimitCost

    @classmethod
    def of(cls, status: DayStatus) -> Self:
        return cls(
            day=status.day,
            resets_at=day_end(status.day),
            total=SpendingLimitBody.of(status.limits.total, status.total),
            free=SpendingLimitBody.of(status.limits.free, status.free),
            free_guest_spent_cost=status.free_guest_spent,
            free_workspace_limit_cost=status.limits.free_workspace,
        )


def admin_spending_limits_router(spending: ManageSpending) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/billing", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/spending-limits", operation_id="adminGetSpendingLimits")
    async def get_spending_limits() -> SpendingLimitsBody:
        return SpendingLimitsBody.of(await spending.status())

    @router.put("/spending-limits", operation_id="adminSetSpendingLimits")
    async def set_spending_limits(
        actor: CurrentActor, body: SpendingLimitsRequest
    ) -> SpendingLimitsBody:
        limits = SpendingLimits(
            body.total_limit_cost, body.free_limit_cost, body.free_workspace_limit_cost
        )
        try:
            return SpendingLimitsBody.of(await spending.change_limits(actor, limits))
        except LimitOrderError as error:
            errors = [{"field": f"{error.field}_limit_cost", "code": "invalid"}]
            raise ProblemError(422, "validation_failed", extra={"errors": errors}) from None

    return router
