"""Kör okumaların PostgreSQL'deki hali (ports/eval_readings.py)."""

import uuid
from collections.abc import Collection

from codit_platform.audit import write_audit_log
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import (
    audit_logs,
    eval_reading_choices,
    eval_readings,
    eval_verdicts,
)
from model_service.domain.eval_reading import (
    AnswerJudged,
    ChoiceMade,
    EvalReading,
    EvalReadingFinishedError,
    EvalReadingNotFoundError,
    EvalReadingReversedError,
    Judged,
    JudgedAnswer,
)
from model_service.domain.managed_model import Actor

_readings = eval_readings.c
_choices = eval_reading_choices.c
_verdicts = eval_verdicts.c


class SqlEvalReadings:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def start(self, actor: Actor, baseline: uuid.UUID, challenger: uuid.UUID) -> EvalReading:
        async with AsyncSession(self._engine) as session, session.begin():
            new_id = uuid.uuid4()
            runs = {"baseline_run_id": baseline, "challenger_run_id": challenger}
            created = await session.scalar(
                insert(eval_readings)
                .values(id=new_id, created_by=actor.user_id, **runs)
                .on_conflict_do_nothing()
                .returning(_readings.id)
            )
            if created is not None:
                after = {name: str(run_id) for name, run_id in runs.items()}
                await _audit(session, actor, "eval_reading.started", new_id, after)
                return await _one(session, new_id)
            earlier = await _between(session, baseline, challenger)
            if earlier is None:
                raise EvalReadingNotFoundError
            return earlier

    async def one(self, reading_id: uuid.UUID) -> EvalReading:
        async with AsyncSession(self._engine) as session:
            return await _one(session, reading_id)

    async def between(self, baseline: uuid.UUID, challenger: uuid.UUID) -> EvalReading | None:
        async with AsyncSession(self._engine) as session:
            return await _between(session, baseline, challenger)

    async def judged(self, run_ids: Collection[uuid.UUID]) -> Judged:
        async with AsyncSession(self._engine) as session:
            return await _judged(session, run_ids)

    async def decide(
        self, actor: Actor, reading_id: uuid.UUID, decision: ChoiceMade | AnswerJudged
    ) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            if await _is_finished(session, reading_id):
                raise EvalReadingFinishedError
            made = {"decided_by": actor.user_id, "decided_at": func.now()}
            if isinstance(decision, ChoiceMade):
                made |= {"choice": decision.choice}
                await session.execute(
                    insert(eval_reading_choices)
                    .values(reading_id=reading_id, question_id=decision.question_id, **made)
                    .on_conflict_do_update(
                        index_elements=[_choices.reading_id, _choices.question_id], set_=made
                    )
                )
                return
            made |= {"verdict": decision.verdict}
            await session.execute(
                insert(eval_verdicts)
                .values(
                    run_id=decision.run_id,
                    question_id=decision.question_id,
                    reading_id=reading_id,
                    **made,
                )
                .on_conflict_do_update(
                    index_elements=[_verdicts.run_id, _verdicts.question_id],
                    set_=made,
                    # Aynı anda başka bir okumada puanlandıysa ilk karar kalır.
                    where=_verdicts.reading_id == reading_id,
                )
            )

    async def finish(self, actor: Actor, reading_id: uuid.UUID, decision_count: int) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            if await _is_finished(session, reading_id):
                return
            await session.execute(
                update(eval_readings)
                .where(_readings.id == reading_id)
                .values(finished_at=func.now())
            )
            after = {"decision_count": decision_count}
            await _audit(session, actor, "eval_reading.finished", reading_id, after)


async def _is_finished(session: AsyncSession, reading_id: uuid.UUID) -> bool:
    """Satırı kilitler. Kilitsiz, okuma biterken yazılan karar sonucu değiştirirdi."""
    query = select(_readings.finished_at).where(_readings.id == reading_id).with_for_update()
    row = (await session.execute(query)).one_or_none()
    if row is None:
        raise EvalReadingNotFoundError
    return row.finished_at is not None


async def _between(
    session: AsyncSession, baseline: uuid.UUID, challenger: uuid.UUID
) -> EvalReading | None:
    first, second = _readings.baseline_run_id, _readings.challenger_run_id
    query = select(_readings.id, first).where(
        or_(
            (first == baseline) & (second == challenger),
            (first == challenger) & (second == baseline),
        )
    )
    row = (await session.execute(query)).one_or_none()
    if row is None:
        return None
    if row.baseline_run_id != baseline:
        raise EvalReadingReversedError
    return await _one(session, row.id)


async def _one(session: AsyncSession, reading_id: uuid.UUID) -> EvalReading:
    row = (
        await session.execute(select(eval_readings).where(_readings.id == reading_id))
    ).one_or_none()
    if row is None:
        raise EvalReadingNotFoundError
    choices = await session.execute(
        select(_choices.question_id, _choices.choice).where(_choices.reading_id == reading_id)
    )
    return EvalReading(
        id=row.id,
        baseline_run_id=row.baseline_run_id,
        challenger_run_id=row.challenger_run_id,
        created_at=row.created_at,
        finished_at=row.finished_at,
        choices={item.question_id: item.choice for item in choices},
        judged=await _judged(session, (row.baseline_run_id, row.challenger_run_id)),
    )


async def _judged(session: AsyncSession, run_ids: Collection[uuid.UUID]) -> Judged:
    query = (
        select(eval_verdicts, _readings.finished_at)
        .join(eval_readings, _readings.id == _verdicts.reading_id)
        .where(_verdicts.run_id.in_(run_ids))
    )
    return {
        (row.run_id, row.question_id): JudgedAnswer(
            row.verdict, row.reading_id, row.finished_at is not None
        )
        for row in await session.execute(query)
    }


async def _audit(
    session: AsyncSession,
    actor: Actor,
    action: str,
    reading_id: uuid.UUID,
    after: dict[str, str] | dict[str, int],
) -> None:
    await write_audit_log(
        session,
        audit_logs,
        actor_user_id=actor.user_id,
        actor_roles=actor.roles,
        action=action,
        target_type="eval_reading",
        target_id=str(reading_id),
        before=None,
        after=after,
    )
