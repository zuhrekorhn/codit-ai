"""Kullanım senaryoları: yöneticinin satılacak şeylerin menüsünü yönetmesi."""

import uuid
from datetime import datetime

from billing_service.domain.credit_rate import CreditsPerUsd
from billing_service.domain.manual_credit import Actor
from billing_service.domain.offer import Menu, Offer, OfferContent
from billing_service.ports.offers import Offers


class ManageOffers:
    def __init__(self, offers: Offers) -> None:
        self._offers = offers

    async def read(self) -> Menu:
        return await self._offers.read()

    async def add(self, actor: Actor, content: OfferContent, seen_rate: CreditsPerUsd) -> Offer:
        content.check_sellable()
        return await self._offers.add(actor, content, seen_rate)

    async def change(
        self,
        actor: Actor,
        offer_id: uuid.UUID,
        content: OfferContent,
        *,
        seen_at: datetime,
        seen_rate: CreditsPerUsd,
    ) -> Offer:
        content.check_sellable()
        return await self._offers.change(
            actor, offer_id, content, seen_at=seen_at, seen_rate=seen_rate
        )
