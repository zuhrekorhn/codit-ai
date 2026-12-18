"""Admin'in yönettiği model: katalog bilgileri, şu anki fiyatı ve kullanıldığı kurallar."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from model_service.domain.pricing import LongInputPrice, TokenPrice
from model_service.domain.selection import ModelKind, ModelStatus, ReasoningEffort

Provider = Literal["anthropic", "openai", "google", "deepseek", "fal"]
Gateway = Literal["litellm", "fal"]
PriceUnit = Literal["image", "video_second"]


# Her modelin fiyat birimi. None, token fiyatı demektir.
_PRICE_UNITS: dict[ModelKind, PriceUnit | None] = {
    "text": None,
    "image": "image",
    "video": "video_second",
}


class ModelNotFoundError(Exception):
    """Katalogda bu kimlikle model yok."""


class ModelCodeTakenError(Exception):
    """Aynı code ile başka model var."""


class GatewayModelTakenError(Exception):
    """Aynı geçitte aynı adla başka model var."""


class KindMismatchError(Exception):
    """Fiyat modelin türüne uymuyor, ör. metin modeline görsel başına fiyat girilmiş."""


@dataclass(frozen=True)
class Actor:
    """Değişikliği yapan admin. Denetim kaydına yazılır (ADR 0008)."""

    user_id: uuid.UUID
    roles: frozenset[str]


@dataclass(frozen=True)
class PriceAmounts:
    """Fiyat tutarları, USD mikro-cent. Ya token fiyatları ya birim fiyatı doludur."""

    input_per_mtok: int | None
    output_per_mtok: int | None
    cache_read_per_mtok: int | None
    cache_write_per_mtok: int | None
    unit: PriceUnit | None
    unit_price: int | None
    # Giriş long_above_tokens'ı geçince geçerli olan zamlı fiyatlar. Zam yoksa hepsi None.
    long_above_tokens: int | None = None
    long_input_per_mtok: int | None = None
    long_output_per_mtok: int | None = None
    long_cache_read_per_mtok: int | None = None
    long_cache_write_per_mtok: int | None = None


def check_price_fits(kind: ModelKind, amounts: PriceAmounts) -> None:
    """Metin modelinin token fiyatı, görsel ve video modelinin kendi birim fiyatı olur."""
    if amounts.unit != _PRICE_UNITS[kind]:
        raise KindMismatchError


@dataclass(frozen=True)
class NewModel:
    """Admin'in eklemek istediği model ve ilk fiyatı."""

    code: str
    display_name: str
    provider: Provider
    gateway: Gateway
    gateway_model_name: str
    kind: ModelKind
    capabilities: tuple[str, ...]
    context_window: int | None
    max_output_tokens: int | None
    reasoning_effort: ReasoningEffort | None
    price: PriceAmounts

    def __post_init__(self) -> None:
        check_price_fits(self.kind, self.price)


@dataclass(frozen=True)
class Price:
    id: uuid.UUID
    model_id: uuid.UUID
    amounts: PriceAmounts
    valid_from: datetime
    created_by: uuid.UUID
    created_at: datetime

    def for_tokens(self) -> TokenPrice:
        """Maliyet hesabının beklediği hali. Görsel ve video fiyatında token fiyatı yoktur."""
        amounts = self.amounts
        if amounts.input_per_mtok is None or amounts.output_per_mtok is None:
            raise KindMismatchError
        return TokenPrice(
            amounts.input_per_mtok,
            amounts.output_per_mtok,
            amounts.cache_read_per_mtok,
            amounts.cache_write_per_mtok,
            self.valid_from,
            _long_input(amounts),
        )


def _long_input(amounts: PriceAmounts) -> LongInputPrice | None:
    above, input_price = amounts.long_above_tokens, amounts.long_input_per_mtok
    output_price = amounts.long_output_per_mtok
    # Üçü ya birlikte doludur ya birlikte boştur (tables.py).
    if above is None or input_price is None or output_price is None:
        return None
    return LongInputPrice(
        above,
        input_price,
        output_price,
        amounts.long_cache_read_per_mtok,
        amounts.long_cache_write_per_mtok,
    )


@dataclass(frozen=True)
class ManagedModel:
    id: uuid.UUID
    code: str
    display_name: str
    provider: Provider
    gateway: Gateway
    gateway_model_name: str
    kind: ModelKind
    capabilities: tuple[str, ...]
    context_window: int | None
    max_output_tokens: int | None
    reasoning_effort: ReasoningEffort | None
    status: ModelStatus
    current_price: Price
    # Modelin birinci tercih ya da yedek olduğu kuralların görev türleri.
    used_in_rules: tuple[str, ...]
    created_at: datetime
    updated_at: datetime
    activated_at: datetime | None
    deactivated_at: datetime | None
