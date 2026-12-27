"""Hoş geldin kredisinin yönetici uçları. Sözleşmesi contracts/openapi/billing.yaml."""

from typing import Annotated, Any, Self

from codit_platform.auth import current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from billing_service.api.actor import CurrentActor
from billing_service.application.manage_welcome_credit import ManageWelcomeCredit
from billing_service.domain.credit_rate import CreditRateChangedError, CreditsPerUsd
from billing_service.domain.welcome_credit import WelcomeCredit

RATE_CHANGED: dict[int | str, dict[str, Any]] = {
    409: {"description": "Kredi oranı o sırada değişmiş."}
}


class WelcomeCreditBody(BaseModel):
    is_enabled: Annotated[bool, Field(strict=True)]
    # strict: 1.0 ya da "1" sayı sayılmaz. En fazla 10 dolarlık.
    amount_millicredits: Annotated[
        int,
        Field(
            strict=True,
            ge=1,
            le=10_000_000,
            json_schema_extra={"format": "int64"},
        ),
    ]

    credits_per_usd: CreditsPerUsd

    @classmethod
    def of(cls, setting: WelcomeCredit) -> Self:
        return cls(
            is_enabled=setting.is_enabled,
            amount_millicredits=setting.amount_millicredits,
            credits_per_usd=setting.credits_per_usd,
        )


def admin_welcome_credit_router(welcome_credit: ManageWelcomeCredit) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/billing", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/welcome-credit", operation_id="adminGetWelcomeCredit")
    async def get_welcome_credit() -> WelcomeCreditBody:
        return WelcomeCreditBody.of(await welcome_credit.read())

    @router.put("/welcome-credit", operation_id="adminSetWelcomeCredit", responses=RATE_CHANGED)
    async def set_welcome_credit(actor: CurrentActor, body: WelcomeCreditBody) -> WelcomeCreditBody:
        setting = WelcomeCredit(body.is_enabled, body.amount_millicredits, body.credits_per_usd)
        try:
            return WelcomeCreditBody.of(await welcome_credit.change(actor, setting))
        except CreditRateChangedError:
            raise ProblemError(409, "credit_rate_changed") from None

    return router
