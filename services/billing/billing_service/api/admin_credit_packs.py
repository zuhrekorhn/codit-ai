"""Ek kredi paketlerinin yönetici uçları. Sözleşmesi contracts/openapi/billing.yaml."""

import uuid
from datetime import datetime
from typing import Self

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel

from billing_service.api.actor import CurrentActor
from billing_service.api.offers import CONFLICT, NOT_FOUND, OfferContentBody, problems
from billing_service.application.manage_offers import ManageOffers
from billing_service.domain.credit_rate import CreditsPerUsd
from billing_service.domain.offer import Offer, OfferContent


class CreditPackContentBody(OfferContentBody):
    def content(self) -> OfferContent:
        return OfferContent(
            name=self.name,
            price_usd_cents=self.price_usd_cents,
            millicredits=self.millicredits,
            features=(),
            is_active=self.is_active,
        )


class NewCreditPackBody(CreditPackContentBody):
    credits_per_usd: CreditsPerUsd


class CreditPackChangeBody(NewCreditPackBody):
    updated_at: AwareDatetime


class CreditPackBody(CreditPackContentBody):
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
            is_active=content.is_active,
            updated_at=offer.updated_at,
        )


class CreditPackListBody(BaseModel):
    items: list[CreditPackBody]
    credits_per_usd: CreditsPerUsd


def admin_credit_packs_router(packs: ManageOffers) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/billing/credit-packs",
        tags=["admin"],
        dependencies=[Depends(current_admin)],
    )

    @router.get("", operation_id="adminListCreditPacks")
    async def list_packs() -> CreditPackListBody:
        menu = await packs.read()
        items = [CreditPackBody.of(offer) for offer in menu.offers]
        return CreditPackListBody(items=items, credits_per_usd=menu.credits_per_usd)

    @router.post("", operation_id="adminCreateCreditPack", status_code=201, responses=CONFLICT)
    async def create_pack(actor: CurrentActor, body: NewCreditPackBody) -> CreditPackBody:
        with problems("credit_pack"):
            return CreditPackBody.of(await packs.add(actor, body.content(), body.credits_per_usd))

    @router.put(
        "/{pack_id}", operation_id="adminUpdateCreditPack", responses={**NOT_FOUND, **CONFLICT}
    )
    async def update_pack(
        actor: CurrentActor, pack_id: uuid.UUID, body: CreditPackChangeBody
    ) -> CreditPackBody:
        with problems("credit_pack"):
            offer = await packs.change(
                actor,
                pack_id,
                body.content(),
                seen_at=body.updated_at,
                seen_rate=body.credits_per_usd,
            )
            return CreditPackBody.of(offer)

    return router
