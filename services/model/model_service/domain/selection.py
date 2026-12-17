"""Model seçimi ve tahmin kuralları (services/model/SCHEMA.md, Router seçimi)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from model_service.domain.history import messages_to_drop
from model_service.domain.pricing import (
    TokenPrice,
    estimate_input_tokens,
    prices_until,
    worst_case_cost,
)

SelectionMode = Literal["auto", "manual", "trial"]
ModelKind = Literal["text", "image", "video"]
ModelStatus = Literal["test", "active", "inactive"]
# Modelin cevaptan önce ne kadar düşüneceği. "none" düşünmeyi kapatır, None ise ayarın
# belirtilmediğini söyler ve sağlayıcının varsayılanı geçerli olur.
ReasoningEffort = Literal["none", "low", "medium"]

# Bir cevabın süre sınırı (services/chat/SCHEMA.md). Bu süre içinde başlayacak zam da
# hesaba katılır, çünkü cevap isteği o zamdan sonra gelebilir.
COMPLETION_DEADLINE = timedelta(minutes=5)
# Görev türü henüz tahmin edilmiyor.
NO_CLASSIFIER = "none"


class ModelNotAvailableError(Exception):
    """Elle seçilen model katalogda yok ya da aktif bir metin modeli değil."""


class RoutingUnavailableError(Exception):
    """Katalog eksik: kural yok, kuraldaki ana model kullanılamıyor ya da fiyat yok."""


@dataclass(frozen=True)
class CatalogModel:
    """Katalogdaki model, başlamış ve ileri tarihli fiyatlarıyla. Sınırlar metin modelinde dolu."""

    id: uuid.UUID
    kind: ModelKind
    status: ModelStatus
    # LiteLLM'deki adı. Model oradan bu adla çağrılır.
    gateway_model_name: str
    context_window: int | None
    max_output_tokens: int | None
    reasoning_effort: ReasoningEffort | None
    prices: tuple[TokenPrice, ...]


@dataclass(frozen=True)
class RoutingRule:
    primary: CatalogModel
    fallback: CatalogModel | None


@dataclass(frozen=True)
class Selection:
    """Yapılan seçim. chat bunu cevap isteğinde değiştirmeden geri gönderir."""

    selection_mode: SelectionMode
    requested_model_id: uuid.UUID | None
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    task_type: str | None = None
    classifier_version: str = NO_CLASSIFIER


@dataclass(frozen=True)
class Estimate:
    estimated_cost: int
    max_output_tokens: int
    selection: Selection


@dataclass(frozen=True)
class _Candidate:
    """Bu istekte kullanılabilecek model: aktif, metin modeli ve şu an geçerli fiyatı var."""

    id: uuid.UUID
    context_window: int
    max_output_tokens: int
    prices: tuple[TokenPrice, ...]

    def fits(self, input_tokens: int, output_tokens: int) -> bool:
        return input_tokens + output_tokens <= self.context_window


def is_selectable(model: CatalogModel) -> bool:
    """Kullanıcı bu modeli elle seçebilir mi?"""
    return model.kind == "text" and model.status == "active"


def _candidate(model: CatalogModel | None, now: datetime) -> _Candidate | None:
    if model is None or not is_selectable(model):
        return None
    prices = prices_until(model.prices, now, now + COMPLETION_DEADLINE)
    if not prices or model.context_window is None or model.max_output_tokens is None:
        return None
    return _Candidate(model.id, model.context_window, model.max_output_tokens, prices)


def estimate(
    rule: RoutingRule,
    mode: SelectionMode,
    requested_model_id: uuid.UUID | None,
    texts: Sequence[str],
    now: datetime,
) -> Estimate:
    """Kuraldaki modellerden kullanılabilenleri seçer ve en kötü durumdaki maliyeti hesaplar."""
    primary = _candidate(rule.primary, now)
    if primary is None:
        raise RoutingUnavailableError
    max_output = primary.max_output_tokens
    # Cevap üretilirken de aynı kırpma yapılır (application/create_completion.py).
    dropped = messages_to_drop(texts, primary.context_window - max_output)
    input_tokens = estimate_input_tokens(texts[dropped:])
    cost = worst_case_cost(input_tokens, max_output, primary.prices)

    # Kullanılamayan yedek hata değildir, seçimden çıkar. Yoksa boşa denenirdi.
    fallback = _candidate(rule.fallback, now)
    if fallback is not None:
        # Yedeğin cevap sınırı daha kısa olabilir, ondan daha uzunu istenemez.
        fallback_output = min(max_output, fallback.max_output_tokens)
        if fallback.fits(input_tokens, fallback_output):
            cost = max(cost, worst_case_cost(input_tokens, fallback_output, fallback.prices))
        else:
            fallback = None

    return Estimate(
        estimated_cost=cost,
        max_output_tokens=max_output,
        selection=Selection(
            selection_mode=mode,
            requested_model_id=requested_model_id,
            primary_model_id=primary.id,
            fallback_model_id=None if fallback is None else fallback.id,
        ),
    )
