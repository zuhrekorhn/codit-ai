"""chat'in "bugünün sınırı doldu mu" diye sorduğu uç. Sözleşmesi contracts/openapi/billing.yaml."""

from codit_platform.auth import calling_service
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from billing_service.application.manage_spending import ManageSpending


class TodaysLimits(BaseModel):
    is_total_full: bool
    is_free_full: bool


def todays_limits_router(manage: ManageSpending) -> APIRouter:
    router = APIRouter(dependencies=[Depends(calling_service("chat"))])

    @router.get("/internal/spending-limits/today", operation_id="getTodaysLimits")
    async def today() -> TodaysLimits:
        status = await manage.status()
        return TodaysLimits(is_total_full=status.is_total_full, is_free_full=status.is_free_full)

    return router
