"""Aylık planların yönetici uçları. Sözleşmesi contracts/openapi/billing.yaml."""

import uuid
from datetime import datetime
from typing import Annotated, Self

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field

from billing_service.api.actor import CurrentActor
from billing_service.api.offers import CONFLICT, NOT_FOUND, OfferContentBody, problems
from billing_service.application.manage_offers import ManageOffers
from billing_service.domain.credit_rate import CreditsPerUsd
from billing_service.domain.offer import Feature, Offer, OfferContent


class PlanContentBody(OfferContentBody):
    features: Annotated[list[Feature], Field(max_length=1, json_schema_extra={"uniqueItems": True})]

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

    @router.post("", operation_id="adminCreatePlan", status_code=201, responses=CONFLICT)
    async def create_plan(actor: CurrentActor, body: NewPlanBody) -> PlanBody:
        with problems("plan"):
            return PlanBody.of(await plans.add(actor, body.content(), body.credits_per_usd))

    @router.put("/{plan_id}", operation_id="adminUpdatePlan", responses={**NOT_FOUND, **CONFLICT})
    async def update_plan(
        actor: CurrentActor, plan_id: uuid.UUID, body: PlanChangeBody
    ) -> PlanBody:
        with problems("plan"):
            offer = await plans.change(
                actor,
                plan_id,
                body.content(),
                seen_at=body.updated_at,
                seen_rate=body.credits_per_usd,
            )
            return PlanBody.of(offer)

    return router
