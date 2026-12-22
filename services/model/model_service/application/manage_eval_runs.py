"""Admin'in soru setini bir modele sordurması ve sonuçlarına bakması."""

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from model_service.domain.eval_estimate import EvalEstimate, estimate
from model_service.domain.eval_run import (
    EvalAnswer,
    EvalLimits,
    EvalRun,
    EvalScored,
    EvalSet,
    EvalSetChangedError,
    EvalSpending,
    NewRun,
    RunRequest,
    asked_set,
    find_set,
    month_start,
    scored,
)
from model_service.domain.managed_model import (
    Actor,
    InvalidFieldError,
    KindMismatchError,
    ManagedModel,
    ModelNotFoundError,
)
from model_service.domain.system_prompt import PromptNotFoundError, version_number
from model_service.ports.eval_runs import EvalRuns, RunPosition
from model_service.ports.eval_sets import EvalSets
from model_service.ports.managed_models import ManagedModels
from model_service.ports.managed_prompts import ManagedPrompts


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, kw_only=True)
class WantedRun:
    """Yöneticinin seçtiği set, model ve düşünme ayarı."""

    eval_set: str
    model_id: uuid.UUID
    # Düşünme ayarı null olabildiği için "gönderilmedi" ayrıca söylenir. O zaman katalogdaki geçer.
    catalog_effort: bool
    reasoning_effort: str | None

    def effort_for(self, model: ManagedModel) -> str | None:
        return model.reasoning_effort if self.catalog_effort else self.reasoning_effort


@dataclass(frozen=True, kw_only=True)
class StartRun(WantedRun):
    """Başlatma isteği. Sürüm boşsa yayındaki prompt kullanılır."""

    max_cost: int
    system_prompt_version: str | None


class ManageEvalRuns:
    def __init__(
        self,
        sets: EvalSets,
        runs: EvalRuns,
        models: ManagedModels,
        prompts: ManagedPrompts,
        limits: EvalLimits,
        *,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._sets = sets
        self._runs = runs
        self._models = models
        self._prompts = prompts
        self.limits = limits
        self._clock = clock

    def sets(self) -> Sequence[EvalSet]:
        return self._sets.all()

    def scored(self, run: EvalRun) -> EvalScored | None:
        return scored(run, self._sets.all())

    async def spending(self) -> EvalSpending:
        return await self._runs.spending(month_start(self._clock()))

    async def start(self, actor: Actor, request: RunRequest, wanted: StartRun) -> EvalRun:
        eval_set = self._set(wanted.eval_set)
        if wanted.max_cost > self.limits.run:
            raise InvalidFieldError("max_cost")
        model = await self._text_model(wanted.model_id)
        run = NewRun(
            eval_set=eval_set.name,
            set_digest=eval_set.digest,
            question_count=len(eval_set.questions),
            model_id=model.id,
            gateway_model_name=model.gateway_model_name,
            price_id=model.current_price.id,
            reasoning_effort=wanted.effort_for(model),
            system_prompt_version=await self._prompt_number(wanted.system_prompt_version),
            max_cost=wanted.max_cost,
        )
        since = month_start(self._clock())
        monthly_limit = None if model.provider == "fake" else self.limits.monthly
        return await self._runs.start(actor, request, run, since=since, monthly_limit=monthly_limit)

    async def estimate(self, wanted: WantedRun) -> EvalEstimate:
        eval_set = self._set(wanted.eval_set)
        model = await self._text_model(wanted.model_id)
        effort = wanted.effort_for(model)
        # Cevap sınırı yalnızca metin modelinde doludur (tables.py, token_limits).
        if model.max_output_tokens is None:
            raise KindMismatchError
        previous = await self._runs.last_answers(eval_set, model.id, effort)
        price = model.current_price.for_tokens()
        return estimate(eval_set, price, effort, model.max_output_tokens, previous)

    async def page(self, limit: int, before: RunPosition | None) -> list[EvalRun]:
        return await self._runs.page(limit, before)

    async def one(self, run_id: uuid.UUID) -> EvalRun:
        return await self._runs.one(run_id)

    async def answers(self, run_id: uuid.UUID) -> list[tuple[Mapping[str, Any], EvalAnswer]]:
        """Sorular setteki sırayla, cevaplarıyla birlikte. Henüz sorulmayanlar yoktur.

        Setin dosyası sınavdan sonra değiştiyse EvalSetChangedError verir.
        """
        run = await self._runs.one(run_id)
        eval_set = asked_set(run, self._sets.all())
        if eval_set is None:
            raise EvalSetChangedError
        answers = {answer.question_id: answer for answer in await self._runs.answers(run_id)}
        return [(item, answers[item["id"]]) for item in eval_set.questions if item["id"] in answers]

    async def cancel(self, actor: Actor, run_id: uuid.UUID) -> EvalRun:
        return await self._runs.cancel(actor, run_id)

    def _set(self, name: str) -> EvalSet:
        found = find_set(self._sets.all(), name)
        if found is None:
            raise InvalidFieldError("eval_set")
        return found

    async def _text_model(self, model_id: uuid.UUID) -> ManagedModel:
        try:
            model = await self._models.get(model_id)
        except ModelNotFoundError:
            raise InvalidFieldError("model_id") from None
        if model.kind != "text":
            raise KindMismatchError
        return model

    async def _prompt_number(self, version: str | None) -> int:
        if version is None:
            return next(prompt.number for prompt in await self._prompts.all() if prompt.is_live)
        number = version_number(version)
        try:
            if number is not None:
                return (await self._prompts.one(number)).number
        except PromptNotFoundError:
            pass
        raise InvalidFieldError("system_prompt_version")
