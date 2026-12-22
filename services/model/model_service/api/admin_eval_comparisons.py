"""/v1/admin/eval-comparisons ucu. Sözleşmesi contracts/openapi/model.yaml."""

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from model_service.api.admin_common import problems
from model_service.api.admin_eval_runs import EvalRunBody
from model_service.application.compare_evals import CompareEvals, Comparison
from model_service.domain.eval_decision import SCORED_MARGIN, Blocker, Side, Standing
from model_service.domain.eval_run import EvalRun, EvalScored

CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"description": "Setin dosyası değişmiş ya da okuma ters rollerle açılmış."}
}
# Sınavın setin dosyasına bakılarak bulunan sayıları.
type ScoredOf = Callable[[EvalRun], EvalScored | None]


class StandingBody(BaseModel):
    run: EvalRunBody
    correct: int
    invented: int
    unknown: int
    review: int


class VotesBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    baseline: int
    challenger: int
    equal: int


class ReadingProgressBody(BaseModel):
    id: uuid.UUID
    item_count: int
    decided_count: int
    finished_at: datetime | None
    votes: VotesBody | None


class ComparisonBody(BaseModel):
    eval_set: str
    baseline: StandingBody
    challenger: StandingBody
    scored_margin: int
    read_margin: int
    reading: ReadingProgressBody | None
    blockers: list[Blocker]
    winner: Side | None


def admin_eval_comparisons_router(evals: CompareEvals, scored_of: ScoredOf) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/eval-comparisons", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    def _standing(side: Standing) -> StandingBody:
        return StandingBody(
            run=EvalRunBody.of(side.run, scored_of(side.run)),
            correct=side.correct,
            invented=side.invented,
            unknown=side.unknown,
            review=side.review,
        )

    @router.get("", operation_id="adminCompareEvalRuns", responses=CONFLICT)
    async def compare(baseline_run_id: uuid.UUID, challenger_run_id: uuid.UUID) -> ComparisonBody:
        with problems():
            found = await evals.compare(baseline_run_id, challenger_run_id)
        return ComparisonBody(
            eval_set=found.eval_set,
            baseline=_standing(found.baseline),
            challenger=_standing(found.challenger),
            scored_margin=SCORED_MARGIN,
            read_margin=found.read_margin,
            reading=_progress(found),
            blockers=found.blockers,
            winner=found.winner,
        )

    return router


def _progress(found: Comparison) -> ReadingProgressBody | None:
    if found.reading is None:
        return None
    items = found.reading.items
    return ReadingProgressBody(
        id=found.reading.reading.id,
        item_count=len(items),
        decided_count=sum(item.decision is not None for item in items),
        finished_at=found.reading.reading.finished_at,
        votes=None if found.votes is None else VotesBody.model_validate(found.votes),
    )
