"""Admin'in iki sınavı karşılaştırması."""

import uuid
from dataclasses import dataclass

from model_service.application.read_evals import OpenReading, ReadEvals
from model_service.domain.eval_decision import Blocker, Side, Standing, Votes, blockers, winner
from model_service.domain.eval_run import EvalScored, scored
from model_service.ports.eval_readings import EvalReadings


@dataclass(frozen=True)
class Comparison:
    eval_set: str
    baseline: Standing
    challenger: Standing
    # Set iki sınavda da aynıdır, bu yüzden bir kez hesaplanır.
    read_margin: int
    reading: OpenReading | None
    # Okuma bitmediyse None. Ara sonuç okuyanın kararını etkilerdi.
    votes: Votes | None
    blockers: list[Blocker]
    winner: Side | None


class CompareEvals:
    def __init__(self, reads: ReadEvals, readings: EvalReadings) -> None:
        self._reads = reads
        self._readings = readings

    async def compare(self, baseline: uuid.UUID, challenger: uuid.UUID) -> Comparison:
        first, second, eval_set = await self._reads.pair(baseline, challenger)
        found = await self._readings.between(first.id, second.id)
        reading = None if found is None else await self._reads.one(found.id)
        judged = await self._readings.judged((first.id, second.id))
        sides = []
        for run in (first, second):
            verdicts = [
                item.verdict
                for (run_id, _), item in judged.items()
                if run_id == run.id and item.is_final
            ]
            totals = scored(run, [eval_set]) or EvalScored(0, 0)
            sides.append(Standing.of(run, totals, verdicts))
        is_read = reading is not None and reading.reading.finished_at is not None
        votes = Votes.of(list(reading.reading.choices.values())) if reading and is_read else None
        return Comparison(
            eval_set=eval_set.name,
            baseline=sides[0],
            challenger=sides[1],
            read_margin=eval_set.read_margin,
            reading=reading,
            votes=votes,
            blockers=blockers(sides[0], sides[1], votes),
            winner=winner(sides[0], sides[1], votes, eval_set.read_margin),
        )
