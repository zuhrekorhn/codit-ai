"""Model seçimi ve tahmin kuralları (services/model/SCHEMA.md, Router seçimi)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from model_service.domain.history import messages_to_drop
from model_service.domain.pricing import (
    TokenPrice,
    affordable_output,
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
# Tutar sınırı yüzünden cevap bundan kısa kalacaksa istek reddedilir.
SHORTEST_OUTPUT_TOKENS = 1_000
# Görev türü henüz tahmin edilmiyor.
NO_CLASSIFIER = "none"


class ModelNotAvailableError(Exception):
    """Elle seçilen model katalogda yok ya da aktif bir metin modeli değil."""


class CostLimitTooLowError(Exception):
    """Tutar sınırı en kısa cevaba da yetmiyor."""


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
class AnswerLimits:
    """Çağıranın koyduğu sınırlar. None, sınır yok demektir. max_cost USD mikro-cent."""

    max_output_tokens: int | None = None
    max_cost: int | None = None


NO_LIMITS = AnswerLimits()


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

    def longest_output(self, input_tokens: int, wanted: int, max_cost: int | None) -> int | None:
        """wanted'ı aşmayan ve tutara sığan en uzun cevap. Kısa kalacaksa None."""
        longest = min(wanted, self.max_output_tokens)
        if max_cost is None:
            return longest
        affordable = affordable_output(input_tokens, self.prices, max_cost, longest)
        return None if affordable < min(SHORTEST_OUTPUT_TOKENS, longest) else affordable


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
    limits: AnswerLimits = NO_LIMITS,
) -> Estimate:
    """Kuraldaki modellerden kullanılabilenleri seçer ve en kötü durumdaki maliyeti hesaplar."""
    primary = _candidate(rule.primary, now)
    if primary is None:
        raise RoutingUnavailableError
    # Cevap üretilirken de aynı kırpma yapılır (application/create_completion.py). Çağıranın
    # sınırına göre kırpılsaydı girişin uzunluğu cevaba, cevabınki girişe bağlı olurdu.
    dropped = messages_to_drop(texts, primary.context_window - primary.max_output_tokens)
    input_tokens = estimate_input_tokens(texts[dropped:])
    wanted = limits.max_output_tokens or primary.max_output_tokens
    max_output = primary.longest_output(input_tokens, wanted, limits.max_cost)
    if max_output is None:
        raise CostLimitTooLowError

    # Kullanılamayan yedek hata değildir, seçimden çıkar. Yoksa boşa denenirdi.
    fallback = _candidate(rule.fallback, now)
    if fallback is not None:
        # Yedeğin cevap sınırı daha kısa olabilir, ondan daha uzunu istenemez.
        wanted = min(max_output, fallback.max_output_tokens)
        output = fallback.longest_output(input_tokens, wanted, limits.max_cost)
        if output is None or input_tokens + output > fallback.context_window:
            fallback = None
        elif output < wanted:
            # Tutar yedekte daha kısa cevaba yetiyor. Hangisinin cevap vereceği belli değil,
            # sınır ikisi için de aynı olur.
            max_output = output
    used = [primary] if fallback is None else [primary, fallback]
    cost = max(
        worst_case_cost(input_tokens, min(max_output, model.max_output_tokens), model.prices)
        for model in used
    )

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
