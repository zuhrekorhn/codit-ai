"""Fiyat geçmişinin kuralları (services/model/SCHEMA.md, tbl_model_prices)."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Literal

from model_service.domain.managed_model import Price

PriceState = Literal["past", "current", "scheduled"]

# Kayıt sürerken ya da sunucuların saatleri biraz farklıyken yeni fiyat geriye dönük
# uygulanmasın diye bırakılan pay.
MIN_LEAD = timedelta(minutes=1)
# Fiyat bu andan önce başlamalı. PostgreSQL, Python'un okuyamadığı 10000 yılını da saklar.
LATEST_START = datetime(2100, 1, 1, tzinfo=UTC)


class ValidFromInPastError(Exception):
    """Fiyat geçmişten ya da bir dakikadan yakın bir zamandan başlatılmak istendi."""


class PriceExistsError(Exception):
    """Modelin aynı anda başlayan bir fiyatı var."""


class PriceNotFoundError(Exception):
    """Modelin bu kimlikle fiyatı yok."""


class PriceAlreadyEffectiveError(Exception):
    """Fiyat başlamış, bir mesajda kullanılmış olabilir. Silinemez."""


def start_of(requested: datetime | None, now: datetime) -> datetime:
    """Yeni fiyatın başlayacağı an. Admin zaman vermediyse olabilecek en erken an."""
    earliest = now + MIN_LEAD
    if requested is None:
        return earliest
    if requested < earliest:
        raise ValidFromInPastError
    return requested


def with_states(prices: Sequence[Price], now: datetime) -> list[tuple[Price, PriceState]]:
    """Fiyatlar en yeni başlangıç önce gelecek sırada verilir. Başlamış ilk fiyat şu ankidir."""
    result: list[tuple[Price, PriceState]] = []
    started: PriceState = "current"
    for price in prices:
        if price.valid_from > now:
            result.append((price, "scheduled"))
        else:
            result.append((price, started))
            started = "past"
    return result
