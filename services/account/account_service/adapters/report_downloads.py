"""Rapor indirmelerinin PostgreSQL'deki kaydı (ports/report_downloads.py'nin gerçek hali)."""

from datetime import date

from codit_platform.audit import write_audit_log
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from account_service.adapters.tables import audit_logs
from account_service.domain.block import Actor

REPORT_DOWNLOADED = "user_report.downloaded"


class SqlReportDownloads:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def record(self, actor: Actor, first: date, last: date) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action=REPORT_DOWNLOADED,
                target_type="user_report",
                target_id="1",
                after={"from": first.isoformat(), "to": last.isoformat()},
            )
