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
