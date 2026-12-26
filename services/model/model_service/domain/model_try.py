"""Admin'in "Dene" isteğinin harcaması (contracts/events/model.tried.v1.json)."""

import uuid
from dataclasses import dataclass
from typing import Literal

from model_service.domain.completion import FinishReason
from model_service.domain.extra_cost import CostNote, ExtraCost
from model_service.domain.pricing import TokenPrice
from model_service.domain.selection import ReasoningEffort
from model_service.domain.usage import TokenUsage, usage_cost

TryError = Literal[
    "unknown_model", "auth_failed", "rate_limited", "rejected", "timeout", "provider_error"
]


# ProviderError'ın nedeni ve admin'in gördüğü karşılığı. Diğer 4xx kodları rejected,
# geri kalan her neden provider_error olur.
_ERRORS: dict[str, TryError] = {
    "401": "auth_failed",
    "403": "auth_failed",
    "404": "unknown_model",
    "408": "timeout",
    "429": "rate_limited",
    "ReadTimeout": "timeout",
    "unknown_model": "unknown_model",
    "stream_rejected": "rejected",
}
# Kalan istekler de aynı hatayı alır: anahtar ya da modelin adı yanlış.
FATAL_ERRORS: frozenset[TryError | None] = frozenset({"auth_failed", "unknown_model"})


def try_error(reason: str) -> TryError:
    """ProviderError'ın nedenini yöneticinin gördüğü hataya çevirir."""
    if reason in _ERRORS:
        return _ERRORS[reason]
    return "rejected" if reason.startswith("4") else "provider_error"


class TryUnavailableError(Exception):
    """Geçit süre sınırı içinde cevap vermedi. Modele istek gitmedi, olay da yazılmadı."""


@dataclass(frozen=True)
class ModelTry:
    """Bir deneme. Varsayılan değerler sonucu henüz belli olmayan denemenindir.

    Servis istek sürerken çökerse kayda bu hali geçer: sonuç "interrupted", tutar bilinmiyor.
    """

    id: uuid.UUID
    model_id: uuid.UUID
    reasoning_effort: ReasoningEffort | None
    price: TokenPrice
    error: TryError | Literal["interrupted"] | None = "interrupted"
    finish_reason: FinishReason | None = None
    usage: TokenUsage | None = None
    # Sağlayıcı bu istek için ücret almış olabilir mi? Yalnızca token sayısı yokken önemlidir.
    may_be_billed: bool = True
    latency_ms: int | None = None
    # İsteğin gittiği anahtar, bilinmiyorsa None.
    key_id: uuid.UUID | None = None

    @property
    def cost(self) -> int | None:
        """None ise tutar bilinmiyor, 0 ise ücret beklenmiyor."""
        if self.usage is not None:
            return usage_cost(self.usage, self.price)
        return None if self.may_be_billed else 0

    @property
    def cost_notes(self) -> tuple[CostNote, ...]:
        """Tutarın neden tahmini ya da eksik olduğu (contracts/events/README.md)."""
        if self.usage is None:
            return ("cost_unknown",) if self.may_be_billed else ()
        if self.usage.estimated_from_catalog:
            return ("no_usage_reported",)
        if self.usage.counted_by_gateway:
            # Düşünme bu sayılarda yoktur. Panel de gerçek tutarın daha yüksek olabileceğini yazar.
            if self.reasoning_effort == "none":
                return ("counted_text",)
            return ("counted_text", "cost_unknown")
        extra = ExtraCost()
        extra.add_reported(self.usage, self.reasoning_effort)
        return extra.notes
