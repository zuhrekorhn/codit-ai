"""Admin'in yönettiği kuralların PostgreSQL'deki hali (ports/managed_rules.py)."""

from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import audit_logs, routing_rules
from model_service.domain.managed_model import Actor
from model_service.domain.managed_rule import ManagedRule, RuleNotFoundError


class SqlManagedRules:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def all(self) -> list[ManagedRule]:
        async with AsyncSession(self._engine) as session:
            rows = await session.execute(select(routing_rules).order_by(routing_rules.c.task_type))
            return [_rule(row) for row in rows]

    async def delete(self, actor: Actor, task_type: str) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            row = (
                await session.execute(
                    delete(routing_rules)
                    .where(routing_rules.c.task_type == task_type)
                    .returning(routing_rules)
                )
            ).one_or_none()
            if row is None:
                raise RuleNotFoundError
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="routing_rule.deleted",
                target_type="routing_rule",
                target_id=task_type,
                before=_audited(_rule(row)),
            )


def _rule(row: Row[Any]) -> ManagedRule:
    return ManagedRule(
        task_type=row.task_type,
        primary_model_id=row.primary_model_id,
        fallback_model_id=row.fallback_model_id,
        updated_by=row.updated_by,
        updated_at=row.updated_at,
    )


def _audited(rule: ManagedRule) -> dict[str, str | None]:
    fallback = rule.fallback_model_id
    return {
        "primary_model_id": str(rule.primary_model_id),
        "fallback_model_id": None if fallback is None else str(fallback),
    }
