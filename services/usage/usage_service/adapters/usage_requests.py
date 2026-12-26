"""İstek kayıtlarının SQL'i (ports/usage_requests.py'nin gerçek hali)."""

from collections.abc import Iterator, Sequence
from dataclasses import fields

from sqlalchemy import ColumnElement, and_, any_, case, literal, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.model_filter import not_of
from usage_service.adapters.tables import usage_records
from usage_service.domain.deleted_account import DELETED_ACCOUNT_ID
from usage_service.domain.usage_request import ListPosition, RequestFilter, UsageRequest

_columns = usage_records.c
ORIGIN = case(
    (_columns.purpose == "eval", "eval"),
    (_columns.purpose == "route", "route"),
    (_columns.purpose == "summary", "summary"),
    (_columns.purpose == "script", "script"),
    (_columns.source == "admin", "admin"),
    (_columns.workspace_id.is_(None), "trial"),
    (_columns.workspace_id == DELETED_ACCOUNT_ID, "deleted"),
    else_="member",
)
_FIELDS = [
    ORIGIN.label("origin") if field.name == "origin" else _columns[field.name]
    for field in fields(UsageRequest)
]


def _conditions(chosen: RequestFilter) -> Iterator[ColumnElement[bool]]:
    # Sütun güne çevrilmez, yoksa occurred_at'in index'i kullanılamazdı.
    yield _columns.occurred_at >= chosen.days.starts_at
    yield _columns.occurred_at < chosen.days.ends_at
    if chosen.model_id is not None:
        # Maliyet sayfasında ilk modelin satırına yazılan tutarın isteği de bulunabilsin.
        yield or_(
            _columns.model_id == chosen.model_id,
            and_(
                _columns.fallback_from_model_id == chosen.model_id,
                _columns.fallback_from_cost > 0,
            ),
        )
    if chosen.without_models:
        yield not_of(_columns.model_id, chosen.without_models)
    if chosen.status is not None:
        yield _columns.status == chosen.status
    if chosen.origins is not None:
        yield ORIGIN.in_(chosen.origins)
    if chosen.run_name is not None:
        yield _columns.run_name == chosen.run_name
    if chosen.cost_note is not None:
        yield literal(chosen.cost_note) == any_(_columns.cost_notes)


class SqlUsageRequests:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def latest(
        self, chosen: RequestFilter, *, after: ListPosition | None, limit: int
    ) -> Sequence[UsageRequest]:
        order = (_columns.occurred_at, _columns.id)
        query = (
            select(*_FIELDS)
            .where(*_conditions(chosen))
            .order_by(*(column.desc() for column in order))
            .limit(limit)
        )
        if after is not None:
            query = query.where(tuple_(*order) < (after.occurred_at, after.id))
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).mappings().all()
        return [UsageRequest(**row) for row in rows]
