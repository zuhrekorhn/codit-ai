"""Kullanım senaryosu: cevaptan önce modeli seçer ve en kötü durumdaki maliyeti hesaplar."""

import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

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
from model_service.ports.catalog import Catalog

DEFAULT_RULE = "default"
TRIAL_RULE = "trial"


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EstimateCompletion:
    def __init__(self, catalog: Catalog, *, clock: Callable[[], datetime] = _utc_now) -> None:
        self._catalog = catalog
        self._clock = clock

    async def __call__(
        self,
        mode: SelectionMode,
        requested_model_id: uuid.UUID | None,
        texts: Sequence[str],
        limits: AnswerLimits = NO_LIMITS,
    ) -> Estimate:
        """texts modele gidecek mesajlardır. requested_model_id yalnızca manual'de dolu olur."""
        if mode == "manual":
            rule = await self._requested(requested_model_id)
        else:
            rule = await self._routed(mode)
        return estimate(rule, mode, requested_model_id, texts, self._clock(), limits)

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
