"""Admin denetim kaydını okuyan uç (ADR 0008). Her servis onu kendi adresinde açar.

Kullanım (servisin main.py dosyasında):

    app.include_router(
        audit_logs_router(engine, audit_logs, "/v1/admin/model/audit-logs", topics={"rules": [...]})
    )
"""

import uuid
from collections.abc import Collection, Mapping
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import Table, select, tuple_
from sqlalchemy.ext.asyncio import AsyncEngine

from codit_platform.auth import current_admin
from codit_platform.cursors import from_cursor, to_cursor
from codit_platform.day_range import DayRange, day_range
from codit_platform.problems import ProblemError

# Sayfanın kaldığı yer: son kaydın zamanı ve kimliği. Aynı anda yazılan kayıtları kimlik ayırır.
type _Position = tuple[datetime, uuid.UUID]


class AuditLogBody(BaseModel):
    id: uuid.UUID
    occurred_at: datetime
    actor_type: Literal["user", "system"]
    actor_user_id: uuid.UUID | None
    actor_roles: list[str]
    action: str
    target_type: str
    target_id: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    trace_id: str | None


class AuditLogListBody(BaseModel):
    items: list[AuditLogBody]
    next_cursor: str | None


def audit_logs_router(
    engine: AsyncEngine,
    table: Table,
    path: str,
    *,
    topics: Mapping[str, Collection[str]],
    operation_id: str = "adminListAuditLogs",
) -> APIRouter:
    """Yalnızca admin okuyabilir. Kayıtlar en yeniden eskiye döner.

    topics, her konunun işlem adlarıdır. Konular ve operation_id servisin sözleşmesinden gelir.
    """
    router = APIRouter(tags=["admin"], dependencies=[Depends(current_admin)])

    @router.get(path, operation_id=operation_id)
    async def list_audit_logs(
        days: Annotated[DayRange, Depends(day_range)],
        topic: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> AuditLogListBody:
        if topic is not None and topic not in topics:
            errors = [{"field": "topic", "code": "invalid"}]
            raise ProblemError(422, "validation_failed", extra={"errors": errors})
        order = (table.c.occurred_at, table.c.id)
        # Bir fazlası istenir. Gelirse arkada en az bir sayfa daha vardır.
        query = select(table).order_by(*(column.desc() for column in order)).limit(limit + 1)
        if cursor is not None:
            query = query.where(tuple_(*order) < from_cursor("occurred", cursor, _position))
        if topic is not None:
            query = query.where(table.c.action.in_(topics[topic]))
        if actor_user_id is not None:
            query = query.where(table.c.actor_user_id == actor_user_id)
        if days.since is not None:
            query = query.where(table.c.occurred_at >= days.since)
        if days.until is not None:
            query = query.where(table.c.occurred_at < days.until)
        async with engine.connect() as connection:
            rows = (await connection.execute(query)).mappings().all()
        items = [AuditLogBody.model_validate(dict(row)) for row in rows[:limit]]
        return AuditLogListBody(
            items=items, next_cursor=_next_cursor(items[-1]) if len(rows) > limit else None
        )

    return router


def _next_cursor(last: AuditLogBody) -> str:
    return to_cursor("occurred", f"{last.occurred_at.isoformat()}|{last.id}")


def _position(value: str) -> _Position:
    occurred_at, _, id_ = value.partition("|")
    position = datetime.fromisoformat(occurred_at), uuid.UUID(id_)
    if position[0].tzinfo is None:
        raise ValueError
    return position
