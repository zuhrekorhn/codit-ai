"""Günlük harcama sınırlarının yönetici uçları. Sözleşmesi contracts/openapi/billing.yaml."""

from datetime import date, datetime
from typing import Annotated, Self

from codit_platform.auth import current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field

from billing_service.api.actor import CurrentActor
from billing_service.application.manage_spending import ManageSpending
from billing_service.domain.daily_spending import (
    DayStatus,
    LimitChange,
    LimitOrderError,
    LimitsChangedError,
    Usage,
    day_end,
)

# strict: 1.0 ya da "1" sayı sayılmaz. En fazla 1.000 dolar.
LimitCost = Annotated[
    int, Field(strict=True, ge=0, le=100_000_000_000, json_schema_extra={"format": "int64"})
]
OpenAnswers = Annotated[int, Field(strict=True, ge=1, le=20)]
SharePercent = Annotated[int, Field(strict=True, ge=10, le=100)]
Cost = Annotated[int, Field(ge=0, json_schema_extra={"format": "int64"})]


class SpendingLimitsRequest(BaseModel):
    total_limit_cost: LimitCost
    free_limit_cost: LimitCost
    free_workspace_limit_cost: LimitCost
    # Gönderilmeyen değer olduğu gibi kalır.
    max_open_answers: OpenAnswers | None = None
    workspace_share_percent: SharePercent | None = None
    # Yöneticinin gördüğü sınırların değiştiği an.
    updated_at: AwareDatetime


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
    max_open_answers: OpenAnswers
    workspace_share_percent: SharePercent
    updated_at: datetime

    @classmethod
    def of(cls, status: DayStatus) -> Self:
        return cls(
            day=status.day,
            resets_at=day_end(status.day),
            total=SpendingLimitBody.of(status.limits.total, status.total),
            free=SpendingLimitBody.of(status.limits.free, status.free),
            free_guest_spent_cost=status.free_guest_spent,
            free_workspace_limit_cost=status.limits.free_workspace,
            max_open_answers=status.limits.max_open_answers,
            workspace_share_percent=status.limits.workspace_share_percent,
            updated_at=status.limits_updated_at,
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
        change = LimitChange(
            body.total_limit_cost,
            body.free_limit_cost,
            body.free_workspace_limit_cost,
            body.max_open_answers,
            body.workspace_share_percent,
        )
        try:
            status = await spending.change_limits(actor, change, body.updated_at)
            return SpendingLimitsBody.of(status)
        except LimitOrderError as error:
            errors = [{"field": f"{error.field}_limit_cost", "code": "invalid"}]
            raise ProblemError(422, "validation_failed", extra={"errors": errors}) from None

        except LimitsChangedError:
            raise ProblemError(409, "spending_limits_changed") from None

    return router
