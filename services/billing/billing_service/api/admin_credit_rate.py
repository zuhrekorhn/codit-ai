"""Kredi oranının yönetici uçları. Sözleşmesi contracts/openapi/billing.yaml."""

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from billing_service.api.actor import CurrentActor
from billing_service.application.manage_credit_rate import ManageCreditRate
from billing_service.domain.credit_rate import CreditsPerUsd


class CreditRateBody(BaseModel):
    credits_per_usd: CreditsPerUsd


def admin_credit_rate_router(credit_rate: ManageCreditRate) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/billing", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/credit-rate", operation_id="adminGetCreditRate")
    async def get_credit_rate() -> CreditRateBody:
        return CreditRateBody(credits_per_usd=await credit_rate.read())

    @router.put("/credit-rate", operation_id="adminSetCreditRate")
    async def set_credit_rate(actor: CurrentActor, body: CreditRateBody) -> CreditRateBody:
        return CreditRateBody(credits_per_usd=await credit_rate.change(actor, body.credits_per_usd))

    return router
