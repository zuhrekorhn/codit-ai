"""Admin'in iki sınavın cevaplarını model adını görmeden okuması."""

import uuid
from dataclasses import dataclass

from model_service.domain.eval_reading import (
    Decision,
    EvalReading,
    EvalReadingNotFoundError,
    EvalReadingUnfinishedError,
    ReadingItem,
    check_complete,
    decided,
    reading_items,
)
from model_service.domain.eval_run import (
    EvalRun,
    EvalRunNotFoundError,
    EvalSet,
    EvalSetChangedError,
    asked_set,
)
from model_service.domain.managed_model import Actor, InvalidFieldError
from model_service.ports.eval_readings import EvalReadings
from model_service.ports.eval_runs import EvalRuns
from model_service.ports.eval_sets import EvalSets


@dataclass(frozen=True)
class OpenReading:
    reading: EvalReading
    eval_set: str
    items: list[ReadingItem]


class ReadEvals:
    def __init__(self, sets: EvalSets, runs: EvalRuns, readings: EvalReadings) -> None:
        self._sets = sets
        self._runs = runs
        self._readings = readings

    async def start(self, actor: Actor, baseline: uuid.UUID, challenger: uuid.UUID) -> OpenReading:
        first, second, _ = await self.pair(baseline, challenger)
        check_complete(first)
        check_complete(second)
        return await self._opened(await self._readings.start(actor, first.id, second.id))

    async def pair(
        self, baseline: uuid.UUID, challenger: uuid.UUID
    ) -> tuple[EvalRun, EvalRun, EvalSet]:
        """Karşılaştırılabilen iki sınav ve ikisine de sorulan set."""
        first = await self._run(baseline, "baseline_run_id")
        second = await self._run(challenger, "challenger_run_id")
        if first.id == second.id or first.eval_set != second.eval_set:
            raise InvalidFieldError("challenger_run_id")
        return first, second, self._asked(first, second)

    async def one(self, reading_id: uuid.UUID) -> OpenReading:
        return await self._opened(await self._readings.one(reading_id))

    async def decide(
        self, actor: Actor, reading_id: uuid.UUID, item_id: str, decision: Decision
    ) -> None:
        opened = await self.one(reading_id)
        item = next((item for item in opened.items if item.id == item_id), None)
        if item is None:
            raise EvalReadingNotFoundError
        try:
            made = decided(opened.reading, item, decision)
        except ValueError:
            raise InvalidFieldError("decision") from None
        await self._readings.decide(actor, reading_id, made)

    async def finish(self, actor: Actor, reading_id: uuid.UUID) -> OpenReading:
        opened = await self.one(reading_id)
        if any(item.decision is None for item in opened.items):
            raise EvalReadingUnfinishedError
        await self._readings.finish(actor, reading_id, len(opened.items))
        return await self.one(reading_id)

    async def _run(self, run_id: uuid.UUID, field: str) -> EvalRun:
        try:
            return await self._runs.one(run_id)
        except EvalRunNotFoundError:
            raise InvalidFieldError(field) from None

    def _asked(self, first: EvalRun, second: EvalRun) -> EvalSet:
        eval_set = asked_set(first, self._sets.all())
        if eval_set is None or second.set_digest != eval_set.digest:
            raise EvalSetChangedError
        return eval_set

    async def _opened(self, reading: EvalReading) -> OpenReading:
        run_ids = (reading.baseline_run_id, reading.challenger_run_id)
        first, second = [await self._runs.one(run_id) for run_id in run_ids]
        eval_set = self._asked(first, second)
        answers = {
            run_id: {answer.question_id: answer for answer in await self._runs.answers(run_id)}
            for run_id in run_ids
        }
        items = reading_items(reading, eval_set.questions, answers)
        return OpenReading(reading, eval_set.name, items)
