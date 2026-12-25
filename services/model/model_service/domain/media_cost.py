"""Görselin modeli, fiyat kopyası ve tutarları (contracts/openapi/model.yaml, estimateMediaCost).

media-jobs aynı formülü kendi tarafında uygular (contracts/events/README.md), sayılar değişirse
iki taraf birlikte değişir.
"""

import uuid
from dataclasses import dataclass
from typing import Literal

from model_service.domain.image_options import ImageOption
from model_service.domain.managed_model import PriceAmounts
from model_service.domain.pricing import token_cost
from model_service.domain.selection import ModelKind, ModelStatus

# Görselin metni en çok 4.000 karakter, yani en çok 16.000 bayt (media-jobs.yaml, JobRequest).
MAX_PROMPT_BYTES = 16_000
# Bayt düzeyindeki tokenizer'da her token en az bir bayttır, metnin token'ı baytını geçmez.
# Üstüne isteğin kendi payı eklenir (#350'deki ölçümde kısa metin 34 token tuttu).
REQUEST_TOKENS = 50
# Kullanıcıya gösterilen tipik tutar bu kadar giriş token'ı sayar.
TYPICAL_INPUT_TOKENS = 200

NotAvailableReason = Literal[
    "no_rule", "missing", "inactive", "not_image", "no_price", "no_option", "no_key"
]


class MediaNotAvailableError(Exception):
    """Görsel bu modelle üretilemez. Neden yalnızca log'a yazılır."""

    def __init__(self, reason: NotAvailableReason) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class MediaModel:
    """Tahmin için gereken kadarı: model, şu anki fiyatı ve istenen boyut satırı."""

    id: uuid.UUID
    provider: str
    gateway_model_name: str
    kind: ModelKind
    status: ModelStatus
    # Şu an geçerli olan fiyat. Başlamış fiyatı olmayan modelde None.
    price: PriceAmounts | None
    # Boyut tablosunun istenen oran ve kalitedeki satırı. Yoksa None.
    option: ImageOption | None


@dataclass(frozen=True)
class MediaCost:
    model_id: uuid.UUID
    gateway_model_name: str
    option: ImageOption
    price: PriceAmounts
    # Token fiyatında dolu, birim fiyatında None.
    estimated_input_tokens: int | None
    typical_input_tokens: int | None
    estimated_cost: int
    typical_cost: int
    # İsteğin gideceği sağlayıcı anahtarı. Kaydı olmayan anahtarda None.
    key_id: uuid.UUID | None = None


def media_cost(model: MediaModel, prompt_bytes: int | None) -> MediaCost:
    """prompt_bytes metnin UTF-8 bayt sayısıdır. Metin henüz yazılmadıysa None, en uzunu sayılır."""
    if model.status != "active":
        raise MediaNotAvailableError("inactive")
    if model.kind != "image":
        raise MediaNotAvailableError("not_image")
    price, option = model.price, model.option
    if price is None:
        raise MediaNotAvailableError("no_price")
    if option is None:
        raise MediaNotAvailableError("no_option")
    if price.unit_price is not None:
        unit_price = price.unit_price
        return MediaCost(
            model.id, model.gateway_model_name, option, price, None, None, unit_price, unit_price
        )
    per_input, per_output = price.input_per_mtok, price.output_per_mtok
    output_tokens = option.expected_output_tokens
    # Açılan görsel modelinde ikisi de doludur (check_price_fits, boyut tablosunun kuralları).
    if per_input is None or per_output is None or output_tokens is None:
        raise MediaNotAvailableError("no_price")
    estimated_input = (prompt_bytes or MAX_PROMPT_BYTES) + REQUEST_TOKENS
    typical_input = min(TYPICAL_INPUT_TOKENS, estimated_input)
    return MediaCost(
        model.id,
        model.gateway_model_name,
        option,
        price,
        estimated_input,
        typical_input,
        token_cost((estimated_input, per_input), (output_tokens, per_output)),
        token_cost((typical_input, per_input), (output_tokens, per_output)),
    )
