"""Model seçimi ve tahmin kuralları (services/model/SCHEMA.md, Router seçimi)."""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

from model_service.domain.history import ContextTooLongError, ModelLimits, fitted_for_each
from model_service.domain.message import ChatMessage, estimate_history_tokens
from model_service.domain.pricing import (
    TokenPrice,
    affordable_output,
    prices_until,
    worst_case_cost,
)
from model_service.domain.web_search import MAX_SEARCHES, SEARCH_INPUT_TOKENS

SelectionMode = Literal["auto", "manual", "trial"]
ModelKind = Literal["text", "image", "video"]
ModelStatus = Literal["test", "active", "inactive"]
# Modelin cevaptan önce ne kadar düşüneceği. "none" düşünmeyi kapatır, None ise ayarın
# belirtilmediğini söyler ve sağlayıcının varsayılanı geçerli olur.
ReasoningEffort = Literal["none", "low", "medium"]

# Kullanıcı istediği halde neden aranamayacağı (contracts/openapi/model.yaml, web_search_off).
SearchOff = Literal["credit", "model", "unavailable"]

# Bir cevabın süre sınırı (services/chat/SCHEMA.md). Bu süre içinde başlayacak zam da
# hesaba katılır, çünkü cevap isteği o zamdan sonra gelebilir.
COMPLETION_DEADLINE = timedelta(minutes=5)
# Görselin token'ı ölçülmüş firmalar (ADR 0021). Yeni bir firma eklenmeden önce
# scripts/image_input_check.py onunla da çalıştırılır.
MEASURED_IMAGE_PROVIDERS = frozenset({"openai"})
# Girişi ancak işaretlenirse önbelleğe yazan firmalar. Diğerleri kendiliğinden yazar.
MARKED_CACHE_PROVIDERS = frozenset({"anthropic"})
# Tutar sınırı yüzünden cevap bundan kısa kalacaksa istek reddedilir.
SHORTEST_OUTPUT_TOKENS = 1_000
# Görev türü hiç sorulmadı.
NO_CLASSIFIER = "none"


class ModelNotAvailableError(Exception):
    """Elle seçilen model katalogda yok ya da aktif bir metin modeli değil."""


class ModelCannotSeeImagesError(Exception):
    """Son mesajda görsel var ama kullanılabilecek model görsel okuyamıyor."""


class CostLimitTooLowError(Exception):
    """Tutar sınırı en kısa cevaba da yetmiyor."""


class RoutingUnavailableError(Exception):
    """Katalog eksik: kural yok, kuraldaki ana model kullanılamıyor ya da fiyat yok."""


@dataclass(frozen=True)
class CatalogModel:
    """Katalogdaki model, başlamış ve ileri tarihli fiyatlarıyla. Sınırlar metin modelinde dolu."""

    id: uuid.UUID
    provider: str
    kind: ModelKind
    status: ModelStatus
    # LiteLLM'deki adı. Model oradan bu adla çağrılır.
    gateway_model_name: str
    context_window: int | None
    max_output_tokens: int | None
    reasoning_effort: ReasoningEffort | None
    prices: tuple[TokenPrice, ...]
    # Katalogda web_search yeteneği açık mı? Fiyata ayrıca bakılır (searches).
    can_search: bool = False
    # Katalogda vision yeteneği açık mı? Firmaya ayrıca bakılır (sees).
    has_vision: bool = False
    # Bu düşünme ayarında bir cevapta ortalama kaç token düşündüğü. None ise bilinmiyor.
    average_thinking: int | None = None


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
    # Cevap internette arayabilir mi? Rezerv buna göre ayrıldı, cevap da aynı kararı kullanır.
    web_search: bool = False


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
    # Arama istenmediyse ya da açıksa None.
    web_search_off: SearchOff | None = None
    # Cevap kısaldı, arama sığmadı ya da eski mesajlar çıktı. Tür kuralı bunlara değmez.
    is_reduced: bool = False


@dataclass(frozen=True)
class _Candidate:
    """Bu istekte kullanılabilecek model: aktif, metin modeli ve şu an geçerli fiyatı var."""

    id: uuid.UUID
    context_window: int
    max_output_tokens: int
    prices: tuple[TokenPrice, ...]
    searches: bool

    @property
    def limits(self) -> ModelLimits:
        return ModelLimits(self.context_window, self.max_output_tokens)

    def cost(self, input_tokens: int, output_tokens: int) -> int:
        """En kötü durum. Arama açıksa bütün aramaların yapıldığı varsayılır."""
        return self._search_fees() + worst_case_cost(
            self.input_tokens(input_tokens), output_tokens, self.prices
        )

    def input_tokens(self, message_tokens: int) -> int:
        """Modelin göreceği giriş: mesajlar, arama açıksa aramaların getireceği metin de."""
        return message_tokens + (SEARCH_INPUT_TOKENS if self.searches else 0)

    def _search_fees(self) -> int:
        if not self.searches:
            return 0
        return MAX_SEARCHES * max(price.web_search_per_call or 0 for price in self.prices)

    def longest_output(self, input_tokens: int, wanted: int, max_cost: int | None) -> int | None:
        """wanted'ı aşmayan ve tutara sığan en uzun cevap. Kısa kalacaksa None."""
        longest = min(wanted, self.max_output_tokens)
        if max_cost is None:
            return longest
        affordable = affordable_output(
            self.input_tokens(input_tokens), self.prices, max_cost - self._search_fees(), longest
        )
        return None if affordable < min(SHORTEST_OUTPUT_TOKENS, longest) else affordable


def is_selectable(model: CatalogModel) -> bool:
    """Kullanıcı bu modeli elle seçebilir mi?"""
    return model.kind == "text" and model.status == "active"


def searches(model: CatalogModel, prices: Iterable[TokenPrice]) -> bool:
    """Model bu fiyatlarla internette arayabilir mi?

    İleri tarihli bir fiyatta arama ücreti unutulmuş olabilir. Ücreti bilinmeyen arama yapılmaz,
    yoksa tutarı kayda 0 diye geçerdi.
    """
    return model.can_search and all(price.web_search_per_call is not None for price in prices)


def sees(model: CatalogModel) -> bool:
    """Model görsel okuyabilir mi? Görselin tutarını bilmediğim firmada okuyamaz sayılır."""
    return reads_images(model.provider, has_vision=model.has_vision)


def reads_images(provider: str, *, has_vision: bool) -> bool:
    return has_vision and provider in MEASURED_IMAGE_PROVIDERS


def marks_cache(model: CatalogModel, price: TokenPrice) -> bool:
    """İstekte önbelleğe yazılacak yer işaretlensin mi?

    Yazmak normal girişten pahalıdır. Yazma fiyatı girilmemişse tutar eksik hesaplanırdı, o
    modelde önbellek kullanılmaz.
    """
    prices = (price, price.long_input)
    return model.provider in MARKED_CACHE_PROVIDERS and all(
        one is None or one.cache_write_per_mtok is not None for one in prices
    )


def _for_images(rule: RoutingRule, messages: Sequence[ChatMessage]) -> RoutingRule:
    """Son mesajda görsel varsa kuralda yalnızca görsel okuyabilen modeller kalır.

    Eski mesajlardaki görsel modeli değiştirmez. Okuyamayan model onun yerinde not görür.
    """
    if not messages[-1].images:
        return rule
    seeing = [model for model in (rule.primary, rule.fallback) if model and sees(model)]
    if not seeing:
        raise ModelCannotSeeImagesError
    return RoutingRule(seeing[0], seeing[1] if len(seeing) > 1 else None)


def _candidate(model: CatalogModel | None, now: datetime, *, web_search: bool) -> _Candidate | None:
    if model is None or not is_selectable(model):
        return None
    prices = prices_until(model.prices, now, now + COMPLETION_DEADLINE)
    if not prices or model.context_window is None or model.max_output_tokens is None:
        return None
    return _Candidate(
        model.id,
        model.context_window,
        model.max_output_tokens,
        prices,
        web_search and searches(model, prices),
    )


def estimate(
    rule: RoutingRule,
    mode: SelectionMode,
    requested_model_id: uuid.UUID | None,
    messages: Sequence[ChatMessage],
    now: datetime,
    limits: AnswerLimits = NO_LIMITS,
    *,
    web_search: bool = False,
    summary: str | None = None,
) -> Estimate:
    """Kuraldaki modellerden kullanılabilenleri seçer ve en kötü durumdaki maliyeti hesaplar.

    web_search kullanıcının aramayı istediğini söyler. Arama tutara ya da bağlam penceresine
    sığmıyorsa istek reddedilmez, cevap aramasız hesaplanır.
    """
    rule = _for_images(rule, messages)
    primary = _candidate(rule.primary, now, web_search=web_search)
    if primary is None:
        raise RoutingUnavailableError
    selection = Selection(mode, requested_model_id, primary.id, None)
    off: SearchOff | None = "model" if web_search else None
    if primary.searches:
        fallback = _candidate(rule.fallback, now, web_search=True)
        try:
            return _estimate(primary, fallback, selection, messages, limits, summary)
        except CostLimitTooLowError:
            off = "credit"
        except ContextTooLongError:
            off = "unavailable"
        primary = replace(primary, searches=False)
    fallback = _candidate(rule.fallback, now, web_search=False)
    result = _estimate(primary, fallback, selection, messages, limits, summary)
    return replace(
        result,
        web_search_off=off,
        is_reduced=result.is_reduced or off in ("credit", "unavailable"),
    )


def _estimate(
    primary: _Candidate,
    fallback: _Candidate | None,
    selection: Selection,
    messages: Sequence[ChatMessage],
    limits: AnswerLimits,
    summary: str | None,
) -> Estimate:
    # Cevap üretilirken de aynı kırpma yapılır (application/create_completion.py).
    kept, fallback_kept = fitted_for_each(
        messages,
        summary,
        primary.limits,
        None if fallback is None else fallback.limits,
        web_search=primary.searches,
    )
    input_tokens = estimate_history_tokens(kept)
    wanted = limits.max_output_tokens or primary.max_output_tokens
    full_output = min(wanted, primary.max_output_tokens)
    max_output = primary.longest_output(input_tokens, wanted, limits.max_cost)
    if max_output is None:
        raise CostLimitTooLowError

    # Kullanılamayan yedek hata değildir, seçimden çıkar. Yoksa boşa denenirdi.
    used = [(primary, input_tokens)]
    if fallback is not None and fallback_kept is not None:
        fallback_input = estimate_history_tokens(fallback_kept)
        # Yedeğin cevap sınırı daha kısa olabilir, ondan daha uzunu istenemez.
        wanted = min(max_output, fallback.max_output_tokens)
        output = fallback.longest_output(fallback_input, wanted, limits.max_cost)
        if output is not None:
            used.append((fallback, fallback_input))
            if output < wanted:
                # Tutar yedekte daha kısa cevaba yetiyor. Hangisinin cevap vereceği belli değil,
                # sınır ikisi için de aynı olur.
                max_output = output
    cost = max(
        model.cost(tokens, min(max_output, model.max_output_tokens)) for model, tokens in used
    )

    return Estimate(
        estimated_cost=cost,
        max_output_tokens=max_output,
        selection=replace(
            selection,
            fallback_model_id=used[1][0].id if len(used) > 1 else None,
            web_search=primary.searches,
        ),
        is_reduced=len(kept) < len(messages) or max_output < full_output,
    )
