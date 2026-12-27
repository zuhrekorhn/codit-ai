"""Aylık planların yönetici uçları. Sözleşmesi contracts/openapi/billing.yaml."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any, Self

from codit_platform.auth import current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from billing_service.api.actor import CurrentActor
from billing_service.application.manage_offers import ManageOffers
from billing_service.domain.credit_rate import CreditRateChangedError, CreditsPerUsd
from billing_service.domain.offer import (
    Feature,
    Offer,
    OfferChangedError,
    OfferContent,
    OfferLosesMoneyError,
    OfferNameTakenError,
    OfferNotFoundError,
)

_PROBLEMS: dict[type[Exception], tuple[int, str]] = {
    OfferNotFoundError: (404, "not_found"),
    OfferChangedError: (409, "plan_changed"),
    OfferNameTakenError: (409, "plan_name_taken"),
    CreditRateChangedError: (409, "credit_rate_changed"),
    OfferLosesMoneyError: (422, "credits_exceed_price"),
}
_CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"description": "Ad kullanılıyor ya da kayıt veya kredi oranı o sırada değişmiş."}
}
_NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Plan yok."}}

# strict: 1.0 ya da "1" sayı sayılmaz. İkisi de en fazla 1.000 dolarlık.
Price = Annotated[int, Field(strict=True, ge=1, le=100_000, json_schema_extra={"format": "int64"})]
Millicredits = Annotated[
    int, Field(strict=True, ge=1, le=1_000_000_000, json_schema_extra={"format": "int64"})
]


class PlanContentBody(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    price_usd_cents: Price
    millicredits: Millicredits
    features: Annotated[list[Feature], Field(max_length=1, json_schema_extra={"uniqueItems": True})]
    is_active: Annotated[bool, Field(strict=True)]

    def content(self) -> OfferContent:
        return OfferContent(
            name=self.name,
            price_usd_cents=self.price_usd_cents,
            millicredits=self.millicredits,
            features=tuple(self.features),
            is_active=self.is_active,
        )


class NewPlanBody(PlanContentBody):
    credits_per_usd: CreditsPerUsd


class PlanChangeBody(NewPlanBody):
    updated_at: AwareDatetime


class PlanBody(PlanContentBody):
    id: uuid.UUID
    updated_at: datetime

    @classmethod
    def of(cls, offer: Offer) -> Self:
        content = offer.content
        return cls(
            id=offer.id,
            name=content.name,
            price_usd_cents=content.price_usd_cents,
            millicredits=content.millicredits,
            features=list(content.features),
            is_active=content.is_active,
            updated_at=offer.updated_at,
        )


class PlanListBody(BaseModel):
    items: list[PlanBody]
    credits_per_usd: CreditsPerUsd


def admin_plans_router(plans: ManageOffers) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/billing/plans", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListPlans")
    async def list_plans() -> PlanListBody:
        menu = await plans.read()
        items = [PlanBody.of(offer) for offer in menu.offers]
        return PlanListBody(items=items, credits_per_usd=menu.credits_per_usd)

    @router.post("", operation_id="adminCreatePlan", status_code=201, responses=_CONFLICT)
    async def create_plan(actor: CurrentActor, body: NewPlanBody) -> PlanBody:
        with _problems():
            return PlanBody.of(await plans.add(actor, body.content(), body.credits_per_usd))

    @router.put("/{plan_id}", operation_id="adminUpdatePlan", responses={**_NOT_FOUND, **_CONFLICT})
    async def update_plan(
        actor: CurrentActor, plan_id: uuid.UUID, body: PlanChangeBody
    ) -> PlanBody:
        with _problems():
            offer = await plans.change(
                actor,
                plan_id,
                body.content(),
                seen_at=body.updated_at,
                seen_rate=body.credits_per_usd,
            )
            return PlanBody.of(offer)

    return router


@contextmanager
def _problems() -> Iterator[None]:
    try:
        yield
    except tuple(_PROBLEMS) as error:
        status, code = _PROBLEMS[type(error)]
        raise ProblemError(status, code) from None
