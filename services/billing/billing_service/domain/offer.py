"""Sitede satılacak şeylerin menüsü. Fiyatını, kredisini ve satışa açılmasını yönetici seçer."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from billing_service.domain.credit_rate import CreditsPerUsd

# Sohbet her planda vardır, burada yazmaz.
Feature = Literal["image"]

_MILLICREDITS_PER_CENT = 10_000


class OfferNotFoundError(Exception):
    """Bu numarayla kayıt yok."""


class OfferChangedError(Exception):
    """Yönetici formu doldururken başka biri aynı kaydı değiştirmiş."""


class OfferNameTakenError(Exception):
    """Aynı adla başka bir kayıt var."""


class OfferLosesMoneyError(Exception):
    """Kredisinin tamamı harcanırsa modele fiyatından fazlası ödenir."""


@dataclass(frozen=True)
class OfferContent:
    name: str
    price_usd_cents: int
    # Planda her ay verilen kredi.
    millicredits: int
    features: tuple[Feature, ...]
    is_active: bool

    def check_sellable(self) -> None:
        """Vergi ve komisyon oranı kesin değil, onları panel hesaplayıp yalnızca uyarır."""
        if self.is_active and self.millicredits >= self.price_usd_cents * _MILLICREDITS_PER_CENT:
            raise OfferLosesMoneyError


@dataclass(frozen=True)
class Offer:
    id: uuid.UUID
    content: OfferContent
    updated_at: datetime


@dataclass(frozen=True)
class Menu:
    offers: list[Offer]
    credits_per_usd: CreditsPerUsd
