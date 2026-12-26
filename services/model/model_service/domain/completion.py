"""Cevap üretirken modele giden ve modelden gelen parçalar."""

import uuid
from dataclasses import dataclass
from typing import Literal

from model_service.domain.extra_cost import CostNote
from model_service.domain.key_cost import KeyCost
from model_service.domain.pricing import TokenPrice
from model_service.domain.selection import ReasoningEffort
from model_service.domain.usage import NO_SEARCH, SearchSpending, TokenUsage
from model_service.domain.web_search import SearchStep, WebSource

# cancelled'ı sağlayıcı söylemez, kullanıcı cevabı durdurunca biz yazarız.
FinishReason = Literal["stop", "length", "content_filter", "cancelled"]
# contracts/events/README.md, Hata kodları tablosu.
FailureCode = Literal["provider_error", "timeout"]


@dataclass(frozen=True)
class TextChunk:
    """Cevabın yeni gelen metin parçası."""

    text: str


@dataclass(frozen=True)
class Finished:
    """Cevap tamamlandı. usage yalnızca token sayıları gelmediyse None olur."""

    reason: FinishReason
    usage: TokenUsage | None
    # LiteLLM'in hesapladığı tutar, USD mikro-cent. Yalnızca karşılaştırılır (ADR 0017).
    gateway_cost: int | None = None


# Modelin akışındaki parçalar. Aramasız cevapta yalnızca ilk ikisi gelir.
StreamPart = TextChunk | Finished | SearchStep | WebSource


@dataclass(frozen=True)
class CompletionDone:
    """Cevap tamamlandı ya da durduruldu.

    price, isteğin geldiği andaki fiyattır. Giriş uzunsa zamlı fiyatı taşır.
    """

    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    finish_reason: FinishReason
    usage: TokenUsage
    price: TokenPrice
    cost: int
    usage_estimated: bool
    latency_ms: int
    system_prompt_version: str
    # model_id'deki modelin katalogdaki ayarı. Yedeğe geçildiyse yedeğin ayarıdır.
    reasoning_effort: ReasoningEffort | None = None
    # cost'a eklenen, kullanıcıdan alınmayan tahmini tutar ve tutarın neden kesin olmadığı.
    platform_cost: int = 0
    cost_notes: tuple[CostNote, ...] = ()
    search: SearchSpending = NO_SEARCH
    # cost ile platform_cost'un toplamı, isteğin gittiği anahtarlara bölünmüş.
    key_costs: tuple[KeyCost, ...] = ()
    # platform_cost'un yedeğe geçmeden önceki modele ait kısmı.
    fallback_from_cost: int = 0
    # Metindeki sıralarıyla, her adres bir kez.
    sources: tuple[WebSource, ...] = ()


@dataclass(frozen=True)
class CompletionFailed:
    """Cevap hatayla bitti. Hiç metin gelmediyse usage ve price None olur.

    O zaman maliyette yalnızca hatadan önce biten aramaların ücreti vardır.
    """

    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    code: FailureCode
    usage: TokenUsage | None
    price: TokenPrice | None
    cost: int
    usage_estimated: bool
    latency_ms: int
    system_prompt_version: str
    # model_id'deki modelin katalogdaki ayarı. Yedeğe geçildiyse yedeğin ayarıdır.
    reasoning_effort: ReasoningEffort | None = None
    # cost'a eklenen, kullanıcıdan alınmayan tahmini tutar ve tutarın neden kesin olmadığı.
    platform_cost: int = 0
    cost_notes: tuple[CostNote, ...] = ()
    search: SearchSpending = NO_SEARCH
    key_costs: tuple[KeyCost, ...] = ()
    fallback_from_cost: int = 0


# Hatanın türü. Ne yapılacağına bu tür karar verir (SCHEMA.md, "Yedek modele geçiş").
ProviderErrorKind = Literal[
    # Geçici hata: hız sınırı doldu, sağlayıcı çöktü ya da bağlantı hiç kurulamadı.
    "transient",
    # Model sustu ya da bağlantı sonradan koptu. Sağlayıcı bu istek için ücret yazmış olabilir.
    "interrupted",
    # Sağlayıcı isteğin kendisini reddetti.
    "rejected",
    # Anahtar geçersiz ya da hesabın bakiyesi bitmiş. Düzeltmesi bizde.
    "key_rejected",
    # Anahtar bu modeli açmıyor ya da modelin adı yanlış. Düzeltmesi bizde.
    "model_refused",
    # Devre açık, istek hiç gönderilmedi.
    "circuit_open",
]


class ProviderError(Exception):
    """Model cevap veremedi ya da cevap yarıda kesildi.

    reason log içindir: durum kodu ya da hatanın türü. Sağlayıcının hata metni buraya yazılmaz,
    çünkü içinde kullanıcının mesajı geçebilir.

    may_be_billed, sağlayıcının bu istek için ücret almış olabileceğini söyler. kind'dan
    anlaşılmaz: hız sınırı da sağlayıcının çökmesi de "transient"tir, yalnızca ilki ücretsizdir.
    """

    def __init__(self, reason: str, kind: ProviderErrorKind, *, may_be_billed: bool = True) -> None:
        super().__init__(reason)
        self.reason = reason
        self.kind = kind
        self.may_be_billed = may_be_billed
