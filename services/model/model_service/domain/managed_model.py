"""Admin'in yönettiği model: katalog bilgileri, şu anki fiyatı ve kullanıldığı kurallar."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from model_service.domain.selection import ModelKind, ModelStatus

Provider = Literal["anthropic", "openai", "google", "deepseek", "fal"]
Gateway = Literal["litellm", "fal"]
PriceUnit = Literal["image", "video_second"]


class ModelNotFoundError(Exception):
    """Katalogda bu kimlikle model yok."""


@dataclass(frozen=True)
class PriceAmounts:
    """Fiyat tutarları, USD mikro-cent. Ya token fiyatları ya birim fiyatı doludur."""

    input_per_mtok: int | None
    output_per_mtok: int | None
    cache_read_per_mtok: int | None
    cache_write_per_mtok: int | None
    unit: PriceUnit | None
    unit_price: int | None


@dataclass(frozen=True)
class Price:
    id: uuid.UUID
    model_id: uuid.UUID
    amounts: PriceAmounts
    valid_from: datetime
    created_by: uuid.UUID
    created_at: datetime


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
    status: ModelStatus
    current_price: Price
    # Modelin birinci tercih ya da yedek olduğu kuralların görev türleri.
    used_in_rules: tuple[str, ...]
    created_at: datetime
    updated_at: datetime
    activated_at: datetime | None
    deactivated_at: datetime | None
