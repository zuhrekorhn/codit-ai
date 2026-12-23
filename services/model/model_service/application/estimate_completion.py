"""Kullanım senaryosu: cevaptan önce modeli seçer ve en kötü durumdaki maliyeti hesaplar."""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime

from model_service.domain.history import ContextTooLongError
from model_service.domain.message import ChatMessage
from model_service.domain.selection import (
    NO_LIMITS,
    AnswerLimits,
    CostLimitTooLowError,
    Estimate,
    ModelNotAvailableError,
    RoutingRule,
    RoutingUnavailableError,
    SelectionMode,
    estimate,
    is_selectable,
)
from model_service.domain.task_type import NOT_ASKED, TASK_TYPES, TaskGuess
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
        earlier_task_types: Sequence[str | None] = (),
        ignore_task_rules: bool = False,
    ) -> Estimate:
        """messages modele gidecek geçmiştir. requested_model_id yalnızca manual'de dolu olur.

        web_search kullanıcının isteğidir. Aramanın açık olup olmadığını sonuçtaki seçim söyler.
        summary, messages'tan önceki bölümün özetidir. Cevap isteğinde de aynısı gelir.
        task son sorunun türüdür, seçimle birlikte kaydedilir. earlier_task_types sohbetteki önceki
        soruların türleridir, eskiden yeniye. Türün kuralı varsa model oradan gelir (#349).
        """
        ready = web_search and await self._has_search_section()
        now = self._clock()

        def estimated(rule: RoutingRule) -> Estimate:
            return estimate(
                rule,
                mode,
                requested_model_id,
                messages,
                now,
                limits,
                web_search=ready,
                summary=summary,
            )

        # Türler görselsiz sorulan metinden çıkıyor, görselli soruda kural neye baktığını bilemez.
        by_task = mode == "auto" and not ignore_task_rules and not messages[-1].images
        special = await self._task_rule([*earlier_task_types, task.task_type]) if by_task else None
        if mode == "manual":
            result = estimated(await self._requested(requested_model_id))
        elif special is None:
            result = estimated(await self._routed(mode))
        else:
            result = _preferred(special, await self._routed(mode), estimated)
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

    async def _task_rule(self, task_types: Sequence[str | None]) -> RoutingRule | None:
        """Sohbette kuralı olan ilk tür. Model her soruda değişseydi önbellek baştan yazılırdı."""
        # Kural adı olan ama tür olmayan bir ad (ör. router) buradan seçilemez.
        for task_type in dict.fromkeys(task_types):
            if task_type in TASK_TYPES:
                rule = await self._catalog.rule(task_type)
                if rule is not None:
                    return rule
        return None

    async def _routed(self, mode: SelectionMode) -> RoutingRule:
        rule = await self._catalog.rule(TRIAL_RULE) if mode == "trial" else None
        rule = rule or await self._catalog.rule(DEFAULT_RULE)
        if rule is None:
            raise RoutingUnavailableError
        return rule


def _preferred(
    special: RoutingRule, general: RoutingRule, estimated: Callable[[RoutingRule], Estimate]
) -> Estimate:
    """Türün kuralı tam cevap verebiliyorsa o, veremiyorsa genel kural.

    İkisi de tam cevap veremiyorsa daha uzun yazabilen seçilir, eşitlikte model değişmez.
    """
    unusable = (RoutingUnavailableError, ContextTooLongError, CostLimitTooLowError)
    try:
        result = estimated(special)
    except unusable:
        return estimated(general)
    if not result.is_reduced:
        return result
    try:
        other = estimated(general)
    except unusable:
        return result
    is_better = not other.is_reduced or other.max_output_tokens > result.max_output_tokens
    return other if is_better else result
