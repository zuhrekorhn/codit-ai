"""Düşünme sayılarının PostgreSQL'de toplanması ve ortalamanın okunması."""

import uuid
from typing import Any

from sqlalchemy import ColumnElement, Integer, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.tables import eval_answers, eval_runs, models, thinking_daily
from model_service.domain.selection import ReasoningEffort
from model_service.domain.thinking import MIN_ANSWERS, RECENT_DAYS
from model_service.ports.thinking_counts import ThinkingCountsUnavailableError

# Günü veritabanı belirler. Servisin kopyalarının saati farklı olsa da gün aynı olur.
_TODAY = func.timezone("Europe/Istanbul", func.now()).cast(thinking_daily.c.day.type)
_DAYS = thinking_daily.c
_RECENT = _DAYS.day > _TODAY - RECENT_DAYS


class SqlThinkingCounts:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add(self, model_id: uuid.UUID, effort: ReasoningEffort, tokens: int) -> None:
        # Toplama tek cümlede yapılır. Aynı anda biten cevaplar birbirinin sayısını ezmez.
        row = insert(thinking_daily).values(
            model_id=model_id,
            reasoning_effort=effort,
            day=_TODAY,
            answer_count=1,
            thinking_tokens=tokens,
        )
        table, new = thinking_daily.c, row.excluded
        add = row.on_conflict_do_update(
            index_elements=[table.model_id, table.reasoning_effort, table.day],
            set_={
                "answer_count": table.answer_count + new.answer_count,
                "thinking_tokens": table.thinking_tokens + new.thinking_tokens,
            },
        )
        try:
            async with self._engine.begin() as connection:
                await connection.execute(add)
        except SQLAlchemyError as error:
            raise ThinkingCountsUnavailableError(type(error).__name__) from error


def average_thinking() -> ColumnElement[int]:
    """tbl_models sorgusuna eklenen sütun: modelin bugünkü ayarındaki düşünme ortalaması.

    Önce son günlere, sonra bütün günlere, en son soru setine bakılır. Yeterli cevap bulunan ilk
    yerde durur, sonrakiler çalışmaz. Hiçbiri yetmezse NULL döner.
    """
    answers = func.round(func.sum(_DAYS.thinking_tokens) / func.sum(_DAYS.answer_count))
    evals = func.round(func.avg(eval_answers.c.reasoning_tokens))
    return func.coalesce(
        _from_answers(answers, _RECENT), _from_answers(answers), _from_evals(evals)
    ).label("average_thinking")


def thinking_answers() -> ColumnElement[int]:
    """Ortalamanın alındığı cevap sayısı. Ortalama yoksa sohbette şimdiye kadar sayılan cevap."""
    answers = func.sum(_DAYS.answer_count)
    return func.coalesce(
        _from_answers(answers, _RECENT),
        _from_answers(answers),
        _from_evals(func.count(eval_answers.c.reasoning_tokens)),
        _from_answers(answers, at_least=1),
        0,
    ).label("thinking_answers")


def _from_answers(
    value: ColumnElement[Any], *where: ColumnElement[bool], at_least: int = MIN_ANSWERS
) -> ColumnElement[int]:
    return (
        select(cast(value, Integer))
        .where(
            _DAYS.model_id == models.c.id,
            _DAYS.reasoning_effort == models.c.reasoning_effort,
            *where,
        )
        .having(func.sum(_DAYS.answer_count) >= at_least)
        .correlate(models)
        .scalar_subquery()
    )


def _from_evals(value: ColumnElement[Any]) -> ColumnElement[int]:
    """Henüz kullanılmayan modelin tahmini. Geçit adı değişmişse eski sınav sayılmaz."""
    return (
        select(cast(value, Integer))
        .join_from(eval_answers, eval_runs, eval_answers.c.run_id == eval_runs.c.id)
        .where(
            eval_runs.c.model_id == models.c.id,
            eval_runs.c.reasoning_effort == models.c.reasoning_effort,
            eval_runs.c.gateway_model_name == models.c.gateway_model_name,
            eval_answers.c.status == "answered",
        )
        .having(func.count(eval_answers.c.reasoning_tokens) >= MIN_ANSWERS)
        .correlate(models)
        .scalar_subquery()
    )
