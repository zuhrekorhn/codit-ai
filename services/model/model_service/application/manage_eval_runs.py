"""Admin'in soru setini bir modele sordurması ve sonuçlarına bakması."""

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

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


@dataclass(frozen=True)
class StartRun:
    """Yöneticinin isteği. Boş bırakılan alanların yerine o anki ayarlar geçer."""

    eval_set: str
    model_id: uuid.UUID
    max_cost: int
    # Düşünme ayarı null olabildiği için "gönderilmedi" ayrıca söylenir.
    catalog_effort: bool
    reasoning_effort: str | None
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
        eval_set = find_set(self._sets.all(), wanted.eval_set)
        if eval_set is None:
            raise InvalidFieldError("eval_set")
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
            reasoning_effort=(
                model.reasoning_effort if wanted.catalog_effort else wanted.reasoning_effort
            ),
            system_prompt_version=await self._prompt_number(wanted.system_prompt_version),
            max_cost=wanted.max_cost,
        )
        since = month_start(self._clock())
        return await self._runs.start(
            actor, request, run, since=since, monthly_limit=self.limits.monthly
        )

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
