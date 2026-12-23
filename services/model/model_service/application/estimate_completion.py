"""Kullanım senaryosu: cevaptan önce modeli seçer ve en kötü durumdaki maliyeti hesaplar."""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime

from model_service.domain.message import ChatMessage
from model_service.domain.selection import (
    NO_LIMITS,
    AnswerLimits,
    Estimate,
    ModelNotAvailableError,
    RoutingRule,
    RoutingUnavailableError,
    SelectionMode,
    estimate,
    is_selectable,
)
from model_service.domain.task_type import NOT_ASKED, TaskGuess
from model_service.ports.catalog import Catalog
from model_service.ports.system_prompts import LivePrompt

DEFAULT_RULE = "default"
TRIAL_RULE = "trial"


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EstimateCompletion:
    def __init__(
        self, catalog: Catalog, prompt: LivePrompt, *, clock: Callable[[], datetime] = _utc_now
    ) -> None:
        self._catalog = catalog
        self._prompt = prompt
        self._clock = clock

    async def __call__(
        self,
        mode: SelectionMode,
        requested_model_id: uuid.UUID | None,
        messages: Sequence[ChatMessage],
        limits: AnswerLimits = NO_LIMITS,
        *,
        web_search: bool = False,
        task: TaskGuess = NOT_ASKED,
        summary: str | None = None,
    ) -> Estimate:
        """messages modele gidecek geçmiştir. requested_model_id yalnızca manual'de dolu olur.

        web_search kullanıcının isteğidir. Aramanın açık olup olmadığını sonuçtaki seçim söyler.
        summary, messages'tan önceki bölümün özetidir. Cevap isteğinde de aynısı gelir.
        task yalnızca seçimle birlikte kaydedilir, modeli değiştirmez.
        """
        if mode == "manual":
            rule = await self._requested(requested_model_id)
        else:
            rule = await self._routed(mode)
        ready = web_search and await self._has_search_section()
        result = estimate(
            rule,
            mode,
            requested_model_id,
            messages,
            self._clock(),
            limits,
            web_search=ready,
            summary=summary,
        )
        if web_search and not ready:
            result = replace(result, web_search_off="unavailable")
        selection = replace(
            result.selection,
            task_type=task.task_type,
            classifier_version=task.classifier_version,
        )
        return replace(result, selection=selection)

    async def _has_search_section(self) -> bool:
        """Arama bölümü olmayan promptla aranmaz: model web sayfasına karşı uyarılmamış olurdu."""
        prompt = await self._prompt.live()
        return prompt is not None and prompt.search_text is not None

    async def _requested(self, model_id: uuid.UUID | None) -> RoutingRule:
        """Elle seçilen model tek başına kullanılır, yedeği olmaz."""
        model = None if model_id is None else await self._catalog.model(model_id)
        if model is None or not is_selectable(model):
            raise ModelNotAvailableError
        return RoutingRule(model, None)

    async def _routed(self, mode: SelectionMode) -> RoutingRule:
        rule = await self._catalog.rule(TRIAL_RULE) if mode == "trial" else None
        rule = rule or await self._catalog.rule(DEFAULT_RULE)
        if rule is None:
            raise RoutingUnavailableError
        return rule
