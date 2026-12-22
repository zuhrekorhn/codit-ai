"""/v1/admin/eval-sets ve /v1/admin/eval-runs uçları. Sözleşmesi contracts/openapi/model.yaml."""

import hashlib
import json
import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any

from codit_platform.auth import current_admin
from codit_platform.cursors import from_cursor, to_cursor
from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from model_service.api.admin_common import CurrentActor, problems
from model_service.application.manage_eval_runs import ManageEvalRuns, StartRun, WantedRun
from model_service.domain.eval_estimate import Basis
from model_service.domain.eval_run import (
    AnswerStatus,
    EvalAnswer,
    EvalRun,
    EvalScored,
    Outcome,
    RunRequest,
    RunStatus,
    Scoring,
)
from model_service.domain.eval_scoring import prompt_for
from model_service.domain.selection import ReasoningEffort
from model_service.domain.system_prompt import version_label
from model_service.ports.eval_runs import RunPosition

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Çalıştırma yok."}}
SET_CHANGED: dict[int | str, dict[str, Any]] = {
    409: {"description": "Setin dosyası sınavdan sonra değişmiş."}
}


class EvalSetBody(BaseModel):
    name: str
    question_count: int
    blind_count: int
    task_types: list[str]


class EvalBudgetBody(BaseModel):
    spent_this_month: int
    reserved: int
    monthly_limit: int
    run_limit: int


class EvalSetListBody(BaseModel):
    items: list[EvalSetBody]
    budget: EvalBudgetBody


class EvalCountsBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    asking: int
    correct: int
    wrong: int
    unknown: int
    review: int
    blind: int
    failed: int


class EvalScoredBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    question_count: int
    invented: int


class EvalRunBody(BaseModel):
    id: uuid.UUID
    eval_set: str
    model_id: uuid.UUID
    reasoning_effort: str | None
    system_prompt_version: str
    status: RunStatus
    max_cost: int
    cost: int
    question_count: int
    counts: EvalCountsBody
    scored: EvalScoredBody | None
    median_first_text_ms: int | None
    created_by: uuid.UUID
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def of(cls, run: EvalRun, scored: EvalScored | None) -> "EvalRunBody":
        return cls(
            id=run.id,
            eval_set=run.eval_set,
            model_id=run.model_id,
            reasoning_effort=run.reasoning_effort,
            system_prompt_version=version_label(run.system_prompt_version),
            status=run.status,
            max_cost=run.max_cost,
            cost=run.cost,
            question_count=run.question_count,
            counts=EvalCountsBody.model_validate(run.counts),
            scored=None if scored is None else EvalScoredBody.model_validate(scored),
            median_first_text_ms=run.median_first_text_ms,
            created_by=run.created_by,
            created_at=run.created_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
        )


class EvalRunListBody(BaseModel):
    items: list[EvalRunBody]
    next_cursor: str | None


class EstimateRunBody(BaseModel):
    eval_set: str = Field(min_length=1, max_length=100)
    model_id: uuid.UUID
    # Gönderilmezse katalogdaki ayar geçerlidir. null gönderilirse modele ayar gitmez.
    reasoning_effort: ReasoningEffort | None = None

    def wanted(self) -> WantedRun:
        return WantedRun(
            eval_set=self.eval_set,
            model_id=self.model_id,
            catalog_effort="reasoning_effort" not in self.model_fields_set,
            reasoning_effort=self.reasoning_effort,
        )


class EvalEstimateBody(BaseModel):
    basis: Basis
    estimated_cost: int
    suggested_max_cost: int


class StartRunBody(EstimateRunBody):
    system_prompt_version: Annotated[str, Field(pattern=r"^v[1-9][0-9]*$")] | None = None
    max_cost: int = Field(gt=0, strict=True)

    def request_hash(self) -> str:
        """Yalnızca gönderilen alanlar girer, çünkü "gönderilmedi" ile null aynı istek değildir."""
        sent = self.model_dump(mode="json", exclude_unset=True)
        return hashlib.sha256(json.dumps(sent, sort_keys=True).encode()).hexdigest()


class EvalAnswerBody(BaseModel):
    question_id: str
    task_type: str
    scoring: Scoring
    prompt: str
    expected: list[str]
    status: AnswerStatus
    answer: str | None
    outcome: Outcome | None
    error_code: str | None
    first_text_ms: int | None
    total_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    cost: int

    @classmethod
    def of(cls, question: Mapping[str, Any], answer: EvalAnswer) -> "EvalAnswerBody":
        return cls(
            question_id=answer.question_id,
            task_type=question["task_type"],
            scoring=question["scoring"],
            prompt=prompt_for(question),
            expected=question.get("answers", []),
            status=answer.status,
            answer=answer.answer,
            outcome=answer.outcome,
            error_code=answer.error_code,
            first_text_ms=answer.first_text_ms,
            total_ms=answer.total_ms,
            input_tokens=answer.input_tokens,
            output_tokens=answer.output_tokens,
            reasoning_tokens=answer.reasoning_tokens,
            cost=answer.cost,
        )


class EvalAnswerListBody(BaseModel):
    items: list[EvalAnswerBody]


def admin_eval_sets_router(evals: ManageEvalRuns) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/eval-sets", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListEvalSets")
    async def list_sets() -> EvalSetListBody:
        spending = await evals.spending()
        items = [
            EvalSetBody(
                name=item.name,
                question_count=len(item.questions),
                blind_count=item.blind_count,
                task_types=item.task_types,
            )
            for item in evals.sets()
        ]
        budget = EvalBudgetBody(
            spent_this_month=spending.spent,
            reserved=spending.reserved,
            monthly_limit=evals.limits.monthly,
            run_limit=evals.limits.run,
        )
        return EvalSetListBody(items=items, budget=budget)

    return router


def admin_eval_runs_router(evals: ManageEvalRuns) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/eval-runs", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    def _body(run: EvalRun) -> EvalRunBody:
        return EvalRunBody.of(run, evals.scored(run))

    @router.get("", operation_id="adminListEvalRuns")
    async def list_runs(
        limit: Annotated[int, Query(ge=1, le=100)] = 20, cursor: str | None = None
    ) -> EvalRunListBody:
        before = None if cursor is None else from_cursor("created", cursor, _position)
        # Bir fazlası istenir. Gelirse arkada en az bir sayfa daha vardır.
        found = await evals.page(limit + 1, before)
        shown = found[:limit]
        last = shown[-1] if len(found) > limit else None
        return EvalRunListBody(
            items=[_body(run) for run in shown],
            next_cursor=last and to_cursor("created", f"{last.created_at.isoformat()}|{last.id}"),
        )

    @router.post("", operation_id="adminStartEvalRun", status_code=201)
    async def start_run(
        actor: CurrentActor,
        idempotency_key: Annotated[uuid.UUID, Header()],
        body: StartRunBody,
    ) -> EvalRunBody:
        wanted = StartRun(
            **vars(body.wanted()),
            max_cost=body.max_cost,
            system_prompt_version=body.system_prompt_version,
        )
        request = RunRequest(idempotency_key, body.request_hash())
        with problems():
            return _body(await evals.start(actor, request, wanted))

    @router.post("/estimate", operation_id="adminEstimateEvalRun")
    async def estimate_run(body: EstimateRunBody) -> EvalEstimateBody:
        with problems():
            found = await evals.estimate(body.wanted())
        return EvalEstimateBody(
            basis=found.basis,
            estimated_cost=found.cost,
            suggested_max_cost=found.suggested_max_cost,
        )

    @router.get("/{run_id}", operation_id="adminGetEvalRun", responses=NOT_FOUND)
    async def get_run(run_id: uuid.UUID) -> EvalRunBody:
        with problems():
            return _body(await evals.one(run_id))

    @router.get(
        "/{run_id}/answers", operation_id="adminListEvalAnswers", responses=NOT_FOUND | SET_CHANGED
    )
    async def list_answers(run_id: uuid.UUID) -> EvalAnswerListBody:
        with problems():
            rows = await evals.answers(run_id)
        return EvalAnswerListBody(items=[EvalAnswerBody.of(*row) for row in rows])

    @router.post("/{run_id}/cancel", operation_id="adminCancelEvalRun", responses=NOT_FOUND)
    async def cancel_run(actor: CurrentActor, run_id: uuid.UUID) -> EvalRunBody:
        with problems():
            return _body(await evals.cancel(actor, run_id))

    return router


def _position(value: str) -> RunPosition:
    created_at, _, run_id = value.partition("|")
    position = datetime.fromisoformat(created_at), uuid.UUID(run_id)
    if position[0].tzinfo is None:
        raise ValueError
    return position
