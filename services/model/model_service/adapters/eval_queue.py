"""Worker'ın yürüttüğü soru seti çalıştırmalarının PostgreSQL'deki hali (ports/eval_queue.py)."""

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from codit_platform.outbox import write_event
from sqlalchemy import Row, exists, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.managed_models import price_from_row
from model_service.adapters.tables import (
    eval_answers,
    eval_runs,
    model_prices,
    models,
    outbox,
    system_prompts,
)
from model_service.adapters.try_events import tried_payload
from model_service.domain.eval_run import (
    ACTIVE,
    INTERRUPTED,
    AskedQuestion,
    EvalJob,
    RunStatus,
)
from model_service.domain.model_try import ModelTry
from model_service.ports.eval_queue import QuestionResult

_runs = eval_runs.c
_answers = eval_answers.c
# Kilit oturuma aittir, transaction'a değil. Sınav dakikalarca sürer, transaction açık kalmamalı.
_TRY_LOCK = text("SELECT pg_try_advisory_lock(hashtextextended('eval_run:' || :id, 0))")
_UNLOCK = text("SELECT pg_advisory_unlock(hashtextextended('eval_run:' || :id, 0))")


class SqlEvalQueue:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def waiting(self) -> list[uuid.UUID]:
        unanswered = exists().where(_answers.run_id == _runs.id, _answers.status == "asking")
        query = (
            select(_runs.id)
            .where(or_(_runs.status.in_(ACTIVE), unanswered))
            .order_by(_runs.created_at)
        )
        async with AsyncSession(self._engine) as session:
            return list(await session.scalars(query))

    @asynccontextmanager
    async def claim(self, run_id: uuid.UUID) -> AsyncGenerator[bool]:
        auto = self._engine.execution_options(isolation_level="AUTOCOMMIT")
        async with auto.connect() as connection:
            claimed = bool(await connection.scalar(_TRY_LOCK, {"id": str(run_id)}))
            try:
                yield claimed
            finally:
                # Bağlantı havuza döner, kilit açık kalsaydı sınav bir daha yürütülemezdi.
                if claimed:
                    await connection.execute(_UNLOCK, {"id": str(run_id)})

    async def open(self, run_id: uuid.UUID) -> EvalJob:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                update(eval_runs)
                .where(_runs.id == run_id, _runs.status == "queued")
                .values(status="running", started_at=func.now())
            )
            job = _job(await _load(session, run_id))
            left = await session.scalars(
                update(eval_answers)
                .where(_answers.run_id == run_id, _answers.status == "asking")
                .values(status="failed", error_code=INTERRUPTED, finished_at=func.now())
                .returning(_answers.question_id)
            )
            # Varsayılan ModelTry sonucu bilinmeyen denemedir.
            for _ in left.all():
                attempt = ModelTry(uuid.uuid4(), job.model_id, job.reasoning_effort, job.price)
                await _write_spending(session, attempt)
            return job

    async def asked(self, run_id: uuid.UUID) -> dict[str, AskedQuestion]:
        query = select(eval_answers).where(_answers.run_id == run_id)
        async with AsyncSession(self._engine) as session:
            return {
                row.question_id: AskedQuestion(row.status, row.error_code, row.attempts, row.cost)
                for row in await session.execute(query)
            }

    async def ask(self, run_id: uuid.UUID, question_id: str, worst_cost: int) -> bool:
        async with AsyncSession(self._engine) as session, session.begin():
            # İptal bu satırı kilitler. Önce o yazdıysa soru sorulmaz.
            query = select(_runs.status).where(_runs.id == run_id).with_for_update(read=True)
            if await session.scalar(query) != "running":
                return False
            statement = insert(eval_answers).values(
                run_id=run_id,
                question_id=question_id,
                status="asking",
                attempts=1,
                cost=worst_cost,
                asked_at=func.now(),
            )
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[_answers.run_id, _answers.question_id],
                    set_={
                        "status": "asking",
                        "error_code": None,
                        "finished_at": None,
                        "attempts": _answers.attempts + 1,
                        "cost": _answers.cost + worst_cost,
                        "asked_at": func.now(),
                    },
                )
            )
            return True

    async def answer(
        self, run_id: uuid.UUID, question_id: str, worst_cost: int, result: QuestionResult
    ) -> None:
        attempt, usage = result.attempt, result.attempt.usage
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                update(eval_answers)
                .where(_answers.run_id == run_id, _answers.question_id == question_id)
                .values(
                    status="answered" if attempt.error is None else "failed",
                    answer=result.answer,
                    outcome=result.outcome,
                    error_code=attempt.error,
                    first_text_ms=result.first_text_ms,
                    total_ms=attempt.latency_ms,
                    input_tokens=usage and usage.input_tokens,
                    output_tokens=usage and usage.output_tokens,
                    reasoning_tokens=usage and usage.reasoning_tokens,
                    cost=_answers.cost - worst_cost + result.cost,
                    finished_at=func.now(),
                )
            )
            await _write_spending(session, attempt)

    async def withdraw(self, run_id: uuid.UUID, question_id: str, worst_cost: int) -> None:
        this = (_answers.run_id == run_id, _answers.question_id == question_id)
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(eval_answers.delete().where(*this, _answers.attempts == 1))
            await session.execute(
                update(eval_answers)
                .where(*this)
                .values(
                    status="failed",
                    error_code=INTERRUPTED,
                    attempts=_answers.attempts - 1,
                    cost=_answers.cost - worst_cost,
                    finished_at=func.now(),
                )
            )

    async def finish(self, run_id: uuid.UUID, status: RunStatus) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                update(eval_runs)
                .where(_runs.id == run_id, _runs.status == "running")
                .values(status=status, finished_at=func.now())
            )


async def _write_spending(session: AsyncSession, attempt: ModelTry) -> None:
    await write_event(
        session,
        outbox,
        event_type="model.tried",
        event_version=1,
        payload=tried_payload(attempt, "eval"),
    )


async def _load(session: AsyncSession, run_id: uuid.UUID) -> tuple[Row[Any], Row[Any]]:
    query = (
        select(
            eval_runs,
            system_prompts.c.text.label("prompt_text"),
            models.c.max_output_tokens,
            models.c.provider,
        )
        .join(system_prompts, system_prompts.c.version == _runs.system_prompt_version)
        .join(models, models.c.id == _runs.model_id)
        .where(_runs.id == run_id)
    )
    run = (await session.execute(query)).one()
    price = (
        await session.execute(select(model_prices).where(model_prices.c.id == run.price_id))
    ).one()
    return run, price


def _job(rows: tuple[Row[Any], Row[Any]]) -> EvalJob:
    run, price = rows
    return EvalJob(
        id=run.id,
        eval_set=run.eval_set,
        set_digest=run.set_digest,
        model_id=run.model_id,
        provider=run.provider,
        gateway_model_name=run.gateway_model_name,
        reasoning_effort=run.reasoning_effort,
        prompt=run.prompt_text,
        price=price_from_row(price).for_tokens(),
        longest_answer=run.max_output_tokens,
        max_cost=run.max_cost,
        running=run.status == "running",
    )
