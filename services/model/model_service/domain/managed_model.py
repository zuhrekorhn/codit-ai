"""Admin'in yönettiği model: katalog bilgileri, şu anki fiyatı ve kullanıldığı kurallar."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from model_service.domain.image_options import ImageOption
from model_service.domain.pricing import LongInputPrice, TokenPrice
from model_service.domain.selection import (
    ModelKind,
    ModelStatus,
    ReasoningEffort,
    reads_images,
)

# fake: infra/fake-provider'a giden modeller. Tutarları gerçek para değildir.
Provider = Literal["anthropic", "openai", "google", "deepseek", "fal", "fake"]
Gateway = Literal["litellm", "fal"]
PriceUnit = Literal["image", "video_second"]


# Modelin türüne ve geçidine göre fiyatın birimi. None, token fiyatı demektir. Geçit değişmediği
# için bir modelin fiyat geçmişinde token ve birim fiyatı karışmaz. Tabloda olmayan eşleşme
# (ör. fal'daki metin modeli) hiç fiyat alamaz.
_PRICE_UNITS: dict[tuple[ModelKind, Gateway], PriceUnit | None] = {
    ("text", "litellm"): None,
    # OpenAI görseli token başına ücretlendiriyor (#350).
    ("image", "litellm"): None,
    ("image", "fal"): "image",
    ("video", "fal"): "video_second",
}


class ModelNotFoundError(Exception):
    """Katalogda bu kimlikle model yok."""


class ModelCodeTakenError(Exception):
    """Aynı code ile başka model var."""


class GatewayModelTakenError(Exception):
    """Aynı geçitte aynı adla başka model var."""


class KindMismatchError(Exception):
    """Fiyat modelin türüne ya da geçidine uymuyor, ör. metin modeline görsel başına fiyat."""


class InvalidFieldError(Exception):
    """Yeni değer diğer alanlara uymuyor, ör. modelin türüne ya da kuralın görev türüne."""

    def __init__(self, field: str) -> None:
        super().__init__(field)
        self.field = field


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
    # Bir web aramasının fiyatı. Aramanın getirdiği metin ayrıca giriş token'ıdır.
    web_search_per_call: int | None = None


def check_price_fits(kind: ModelKind, gateway: Gateway, amounts: PriceAmounts) -> None:
    """Fiyat modelin türüne ve geçidine uymalı (_PRICE_UNITS).

    Görselin token fiyatında yalnızca giriş ve çıkış fiyatı olur. media-jobs'un fiyat kopyasında
    ve media.* olaylarında önbellek, uzun giriş ya da arama fiyatı yok, girilse de kullanılmazdı.
    """
    key = (kind, gateway)
    if key not in _PRICE_UNITS or amounts.unit != _PRICE_UNITS[key]:
        raise KindMismatchError
    if kind == "image" and amounts.unit is None and _has_extra_token_prices(amounts):
        raise KindMismatchError


def _has_extra_token_prices(amounts: PriceAmounts) -> bool:
    extra = (
        amounts.cache_read_per_mtok,
        amounts.cache_write_per_mtok,
        amounts.long_above_tokens,
        amounts.long_input_per_mtok,
        amounts.long_output_per_mtok,
        amounts.long_cache_read_per_mtok,
        amounts.long_cache_write_per_mtok,
        amounts.web_search_per_call,
    )
    return any(value is not None for value in extra)


# Modelin internette aramasını açan yetenek (ADR 0017).
WEB_SEARCH = "web_search"
VISION = "vision"
# Aramayı sağlayıcının kendi aracı yapar, bugün yalnızca OpenAI'ınki bağlı.
SEARCH_PROVIDERS: frozenset[Provider] = frozenset({"openai"})


def can_search(kind: ModelKind, provider: Provider, amounts: PriceAmounts) -> bool:
    """Bu modelde arama açılabilir mi?

    Fiyatı olmayan aramanın ücreti maliyete girmezdi, bu yüzden fiyatsız açılamaz.
    """
    return (
        kind == "text" and provider in SEARCH_PROVIDERS and amounts.web_search_per_call is not None
    )


def search_fits(
    kind: ModelKind, provider: Provider, capabilities: Collection[str], amounts: PriceAmounts
) -> bool:
    """Arama yeteneği bu modele uyuyor mu? Yeteneği olmayan model her zaman uyar."""
    return WEB_SEARCH not in capabilities or can_search(kind, provider, amounts)


@dataclass(frozen=True)
class ThinkingAverage:
    """Modelin bugünkü ayarında bir cevaptaki düşünmesi. Yeterli cevap yoksa ortalama None."""

    average_tokens: int | None
    answer_count: int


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
        check_price_fits(self.kind, self.gateway, self.price)
        if not search_fits(self.kind, self.provider, self.capabilities, self.price):
            raise InvalidFieldError("capabilities")


# Kişinin değil sistemin yazdığı satırların kimliği: başlangıç verisi ve listeden gelen fiyat.
SYSTEM_USER_ID = uuid.UUID(int=0)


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
            amounts.web_search_per_call,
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
    # Düşünmesi kapalı ya da ayarı boş modelde None.
    thinking: ThinkingAverage | None
    status: ModelStatus
    current_price: Price
    # Modelin birinci tercih ya da yedek olduğu kuralların görev türleri.
    used_in_rules: tuple[str, ...]
    # Görsel modelinin boyut tablosu, oran ve kaliteye göre sıralı. Diğer modellerde boş.
    image_options: tuple[ImageOption, ...]
    created_at: datetime
    updated_at: datetime
    activated_at: datetime | None
    deactivated_at: datetime | None
    # Sağlayıcısının bütün modelleriyle birlikte kapatıldı (domain/provider_change.py).
    closed_with_provider: bool

    @property
    def can_see_images(self) -> bool:
        return reads_images(self.provider, has_vision="vision" in self.capabilities)
