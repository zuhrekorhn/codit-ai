"""Bir cevabın harcaması. chat son olayı alamazsa bunu sonradan sorar (#404)."""

import uuid
from dataclasses import dataclass
from typing import Literal, Self

from model_service.domain.completion import CompletionDone, CompletionFailed
from model_service.domain.extra_cost import CostNote
from model_service.domain.key_cost import KeyCost
from model_service.domain.selection import ReasoningEffort


@dataclass(frozen=True)
class CompletionSpending:
    """Alanlar message.failed olayındakilerle aynı adı taşır. Tutarlar USD mikro-cent.

    running: istek modele gitti, sonucu henüz yazılmadı. Tutar o anki tahmindir. model servisi
    çökerse kayıt böyle kalır. finished: tutar son halidir.
    """

    state: Literal["running", "finished"]
    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    input_tokens: int | None
    output_tokens: int | None
    input_per_mtok: int | None
    output_per_mtok: int | None
    cost: int
    platform_cost: int
    cost_notes: tuple[CostNote, ...]
    usage_estimated: bool
    latency_ms: int
    system_prompt_version: str
    reasoning_effort: ReasoningEffort | None
    # Bir önceki sürümün Redis'e yazdığı kayıtta bu alanlar yoktur.
    web_search_calls: int = 0
    web_search_cost: int = 0
    web_search_per_call: int | None = None
    key_costs: tuple[KeyCost, ...] = ()
    fallback_from_cost: int = 0

    @classmethod
    def of(cls, result: CompletionDone | CompletionFailed) -> Self:
        """Biten cevabın harcaması, son olaydakiyle aynıdır."""
        usage, price = result.usage, result.price
        return cls(
            state="finished",
            model_id=result.model_id,
            fallback_from_model_id=result.fallback_from_model_id,
            input_tokens=None if usage is None else usage.input_tokens,
            output_tokens=None if usage is None else usage.output_tokens,
            input_per_mtok=None if price is None else price.input_per_mtok,
            output_per_mtok=None if price is None else price.output_per_mtok,
            cost=result.cost,
            platform_cost=result.platform_cost,
            cost_notes=result.cost_notes,
            usage_estimated=result.usage_estimated,
            latency_ms=result.latency_ms,
            system_prompt_version=result.system_prompt_version,
            reasoning_effort=result.reasoning_effort,
            web_search_calls=result.search.calls,
            web_search_cost=result.search.cost,
            web_search_per_call=result.search.per_call,
            key_costs=result.key_costs,
            fallback_from_cost=result.fallback_from_cost,
        )
