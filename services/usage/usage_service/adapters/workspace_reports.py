"""Çalışma alanlarına göre kullanımın SQL'i (ports/workspace_reports.py'nin gerçek hali)."""

import uuid
from collections.abc import Collection

from sqlalchemy import BigInteger, case, cast, distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.model_filter import not_of
from usage_service.adapters.tables import deleted_accounts, usage_daily
from usage_service.domain.date_range import DateRange
from usage_service.domain.deleted_account import DELETED_ACCOUNT_ID
from usage_service.domain.usage_record import ADMIN_WORKSPACE_ID
from usage_service.domain.workspace_usage import Counts, MemberUsage, WorkspaceRows

_columns = usage_daily.c
# Silmeden sonra gelen kayıt en fazla bir saat kendi kimliğiyle durur, o da burada ayrılır.
_WHO = case(
    (_columns.workspace_id.is_(None), "trial"),
    (
        or_(
            _columns.workspace_id == DELETED_ACCOUNT_ID,
            _columns.workspace_id.in_(select(deleted_accounts.c.workspace_id)),
        ),
        "deleted",
    ),
    else_="member",
).label("who")


class SqlWorkspaceReports:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def by_workspace(
        self, days: DateRange, *, without: Collection[uuid.UUID] = (), limit: int
    ) -> WorkspaceRows:
        rows = (
            select(
                _WHO,
                _columns.workspace_id,
                _columns.request_count,
                _columns.failed_count,
                _columns.total_cost,
            )
            .where(
                _columns.usage_date.between(days.first, days.last),
                _columns.workspace_id.is_distinct_from(ADMIN_WORKSPACE_ID),
                not_of(_columns.model_id, without),
            )
            .subquery()
            .c
        )
        # PostgreSQL bigint toplamını numeric döner, Python'da Decimal olurdu.
        counts = [
            cast(func.sum(rows[name]), BigInteger).label(name)
            for name in ("request_count", "failed_count", "total_cost")
        ]
        groups = select(rows.who, func.count(distinct(rows.workspace_id)), *counts).group_by(
            rows.who
        )
        members = (
            select(rows.workspace_id, *counts)
            .where(rows.who == "member")
            .group_by(rows.workspace_id)
            .order_by(counts[0].desc(), counts[2].desc(), rows.workspace_id)
            .limit(limit)
        )
        async with self._engine.connect() as connection:
            # İki sorgu aynı anı görmeli, yoksa araya giren kayıt "diğer üyeler"i eksiye düşürürdü.
            await connection.execution_options(isolation_level="REPEATABLE READ")
            found = {
                who: (count, Counts(*sums))
                for who, count, *sums in await connection.execute(groups)
            }
            top = (await connection.execute(members)).mappings().all()
        return WorkspaceRows(
            groups={who: sums for who, (_, sums) in found.items()},
            member_count=found["member"][0] if "member" in found else 0,
            members=tuple(MemberUsage(**row) for row in top),
        )
