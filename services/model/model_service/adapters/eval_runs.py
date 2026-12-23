"""Soru seti çalıştırmalarının PostgreSQL'deki hali (ports/eval_runs.py)."""

import uuid
from datetime import datetime
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, Select, case, func, insert, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import audit_logs, eval_answers, eval_runs, model_tries, models
from model_service.domain.eval_run import (
    ACTIVE,
    EvalAnswer,
    EvalCounts,
    EvalRun,
    EvalRunNotFoundError,
    EvalSet,
    EvalSpending,
    IdempotencyKeyReusedError,
    NewRun,
    RunRequest,
    check_budget,
)
from model_service.domain.managed_model import Actor
from model_service.domain.system_prompt import version_label
from model_service.ports.eval_runs import RunPosition

# Kilit olmasaydı aynı anda başlayan iki sınav aylık sınırı birlikte aşabilirdi.
LOCK_KEY = 250_001
_LOCK = text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=LOCK_KEY)

_runs = eval_runs.c
_answers = eval_answers.c
_answered = _answers.status == "answered"
_TOTALS = (
    select(
        _answers.run_id,
        func.sum(_answers.cost).label("cost"),
        func.count().filter(_answers.status == "asking").label("asking"),
        func.count().filter(_answers.outcome == "correct").label("correct"),
        func.count().filter(_answers.outcome == "wrong").label("wrong"),
        func.count().filter(_answers.outcome == "unknown").label("unknown"),
        func.count().filter(_answers.outcome == "review").label("review"),
        func.count().filter(_answered, _answers.outcome.is_(None)).label("blind"),
        func.count().filter(_answers.status == "failed").label("failed"),
        func.array_agg(_answers.question_id).filter(_answers.outcome == "wrong").label("wrong_ids"),
        func.percentile_disc(0.5)
        .within_group(_answers.first_text_ms)
        .label("median_first_text_ms"),
    )
    .group_by(_answers.run_id)
    .subquery()
)
_RUNS: Select[Any] = select(
    eval_runs,
    func.coalesce(_TOTALS.c.cost, 0).label("cost"),
    *(
        func.coalesce(_TOTALS.c[name], 0).label(name)
        for name in ("asking", "correct", "wrong", "unknown", "review", "blind", "failed")
    ),
    _TOTALS.c.wrong_ids,
    _TOTALS.c.median_first_text_ms,
).outerjoin(_TOTALS, _TOTALS.c.run_id == _runs.id)


class SqlEvalRuns:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def start(
        self,
        actor: Actor,
        request: RunRequest,
        run: NewRun,
        *,
        since: datetime,
        monthly_limit: int | None,
    ) -> EvalRun:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(_LOCK)
            earlier = await _earlier(session, actor, request)
            if earlier is not None:
                return await _one(session, earlier)
            check_budget(await read_spending(session, since), run.max_cost, monthly_limit)
            run_id = uuid.uuid4()
            await session.execute(
                insert(eval_runs).values(
                    id=run_id,
                    eval_set=run.eval_set,
                    set_digest=run.set_digest,
                    question_count=run.question_count,
                    model_id=run.model_id,
                    gateway_model_name=run.gateway_model_name,
                    price_id=run.price_id,
                    reasoning_effort=run.reasoning_effort,
                    system_prompt_version=run.system_prompt_version,
                    max_cost=run.max_cost,
                    status="queued",
                    idempotency_key=request.key,
                    request_hash=request.request_hash,
                    created_by=actor.user_id,
                )
            )
            after = {
                "eval_set": run.eval_set,
                "model_id": str(run.model_id),
                "reasoning_effort": run.reasoning_effort,
                "system_prompt_version": version_label(run.system_prompt_version),
                "max_cost": run.max_cost,
            }
            await _audit(session, actor, "eval_run.started", run_id, None, after)
            return await _one(session, run_id)

    async def page(self, limit: int, before: RunPosition | None) -> list[EvalRun]:
        order = (_runs.created_at, _runs.id)
        query = _RUNS.order_by(*(column.desc() for column in order)).limit(limit)
        if before is not None:
            query = query.where(tuple_(*order) < before)
        async with AsyncSession(self._engine) as session:
            return [_run(row) for row in await session.execute(query)]

    async def one(self, run_id: uuid.UUID) -> EvalRun:
        async with AsyncSession(self._engine) as session:
            return await _one(session, run_id)

    async def answers(self, run_id: uuid.UUID) -> list[EvalAnswer]:
        query = select(eval_answers).where(_answers.run_id == run_id)
        async with AsyncSession(self._engine) as session:
            return [_answer(row) for row in await session.execute(query)]

    async def last_answers(
        self, eval_set: EvalSet, model_id: uuid.UUID, reasoning_effort: str | None
    ) -> list[EvalAnswer]:
        last = (
            select(_runs.id)
            .where(
                _runs.set_digest == eval_set.digest,
                _runs.eval_set == eval_set.name,
                _runs.model_id == model_id,
                _runs.reasoning_effort.is_not_distinct_from(reasoning_effort),
                _runs.status == "completed",
            )
            .order_by(_runs.created_at.desc(), _runs.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        query = select(eval_answers).where(_answers.run_id == last)
        async with AsyncSession(self._engine) as session:
            return [_answer(row) for row in await session.execute(query)]

    async def cancel(self, actor: Actor, run_id: uuid.UUID) -> EvalRun:
        async with AsyncSession(self._engine) as session, session.begin():
            locked = select(_runs.status).where(_runs.id == run_id).with_for_update()
            status = await session.scalar(locked)
            if status is None:
                raise EvalRunNotFoundError
            if status in ACTIVE:
                await session.execute(
                    update(eval_runs)
                    .where(_runs.id == run_id)
                    .values(status="cancelled", finished_at=func.now())
                )
                before, after = {"status": status}, {"status": "cancelled"}
                await _audit(session, actor, "eval_run.cancelled", run_id, before, after)
            return await _one(session, run_id)

    async def spending(self, since: datetime) -> EvalSpending:
        async with AsyncSession(self._engine) as session:
            return await read_spending(session, since)


async def _earlier(session: AsyncSession, actor: Actor, request: RunRequest) -> uuid.UUID | None:
    query = select(_runs.id, _runs.request_hash).where(
        _runs.created_by == actor.user_id, _runs.idempotency_key == request.key
    )
    row = (await session.execute(query)).one_or_none()
    if row is None:
        return None
    if row.request_hash != request.request_hash:
        raise IdempotencyKeyReusedError
    found: uuid.UUID = row.id
    return found


async def read_spending(session: AsyncSession, since: datetime) -> EvalSpending:
    """Soru setlerinin ve panelden yapılan tek denemelerin harcaması. İkisinin sınırı ortaktır."""
    # Sahte modellerin tutarı gerçek para değildir.
    is_real = _runs.model_id.in_(select(models.c.id).where(models.c.provider != "fake"))
    spent = (
        select(func.coalesce(func.sum(_answers.cost), 0))
        .select_from(eval_answers)
        .join(eval_runs, _runs.id == _answers.run_id)
        .where(_answers.asked_at >= since, is_real)
    )
    tries = select(func.coalesce(func.sum(model_tries.c.cost), 0)).where(
        model_tries.c.tried_at >= since
    )
    left = _runs.max_cost - func.coalesce(_TOTALS.c.cost, 0)
    reserved = (
        select(func.coalesce(func.sum(case((left > 0, left), else_=0)), 0))
        .select_from(eval_runs)
        .outerjoin(_TOTALS, _TOTALS.c.run_id == _runs.id)
        .where(_runs.status.in_(ACTIVE), is_real)
    )
    # bigint toplamı numeric döner, tutar tam sayı kalmalı.
    return EvalSpending(
        int(await session.scalar(spent) or 0) + int(await session.scalar(tries) or 0),
        int(await session.scalar(reserved) or 0),
    )


async def _one(session: AsyncSession, run_id: uuid.UUID) -> EvalRun:
    row = (await session.execute(_RUNS.where(_runs.id == run_id))).one_or_none()
    if row is None:
        raise EvalRunNotFoundError
    return _run(row)


async def _audit(
    session: AsyncSession,
    actor: Actor,
    action: str,
    run_id: uuid.UUID,
    before: dict[str, Any] | None,
    after: dict[str, Any],
) -> None:
    await write_audit_log(
        session,
        audit_logs,
        actor_user_id=actor.user_id,
        actor_roles=actor.roles,
        action=action,
        target_type="eval_run",
        target_id=str(run_id),
        before=before,
        after=after,
    )


def _run(row: Row[Any]) -> EvalRun:
    return EvalRun(
        id=row.id,
        eval_set=row.eval_set,
        set_digest=row.set_digest,
        model_id=row.model_id,
        reasoning_effort=row.reasoning_effort,
        system_prompt_version=row.system_prompt_version,
        status=row.status,
        max_cost=row.max_cost,
        cost=int(row.cost),
        question_count=row.question_count,
        counts=EvalCounts(
            asking=row.asking,
            correct=row.correct,
            wrong=row.wrong,
            unknown=row.unknown,
            review=row.review,
            blind=row.blind,
            failed=row.failed,
        ),
        wrong_ids=frozenset(row.wrong_ids or ()),
        median_first_text_ms=row.median_first_text_ms,
        created_by=row.created_by,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _answer(row: Row[Any]) -> EvalAnswer:
    return EvalAnswer(
        question_id=row.question_id,
        status=row.status,
        answer=row.answer,
        outcome=row.outcome,
        error_code=row.error_code,
        first_text_ms=row.first_text_ms,
        total_ms=row.total_ms,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        reasoning_tokens=row.reasoning_tokens,
        cost=row.cost,
    )
