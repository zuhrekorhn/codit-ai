"""Satılacak şeylerin menüsü. Gerçek hali adapters/offers.py'de (PostgreSQL)."""

import uuid
from datetime import datetime
from typing import Protocol

from billing_service.domain.credit_rate import CreditsPerUsd
from billing_service.domain.manual_credit import Actor
from billing_service.domain.offer import Menu, Offer, OfferContent


class Offers(Protocol):
    async def read(self) -> Menu: ...

    async def add(self, actor: Actor, content: OfferContent, seen_rate: CreditsPerUsd) -> Offer:
        """Kaydı ve denetim kaydını birlikte yazar."""
        ...

    async def change(
        self,
        actor: Actor,
        offer_id: uuid.UUID,
        content: OfferContent,
        *,
        seen_at: datetime,
        seen_rate: CreditsPerUsd,
    ) -> Offer:
        """seen_at: yöneticinin gördüğü halin updated_at'i. İçerik zaten böyleyse yazmaz."""
        ...
