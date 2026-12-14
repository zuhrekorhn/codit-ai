"""Admin'in yönettiği kuralların PostgreSQL'deki hali (ports/managed_rules.py)."""

import uuid
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import UUID, Row, delete, func, literal_column, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.sql.dml import ReturningInsert

from model_service.adapters.tables import audit_logs, models, routing_rules
from model_service.domain.managed_model import Actor
from model_service.domain.managed_rule import (
    ManagedRule,
    RuleModels,
    RuleNotFoundError,
    check_models,
)


class SqlManagedRules:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def all(self) -> list[ManagedRule]:
        async with AsyncSession(self._engine) as session:
            rows = await session.execute(select(routing_rules).order_by(routing_rules.c.task_type))
            return [_rule(row) for row in rows]

    async def put(
        self, actor: Actor, task_type: str, wanted: RuleModels
    ) -> tuple[ManagedRule, bool]:
        async with AsyncSession(self._engine) as session, session.begin():
            # Modeli kapatan uç aynı satırı FOR UPDATE ile kilitler (managed_models.py), bu
            # yüzden kontrol ile yazma arasında model kapatılamaz. Sıra sözleşmede sabittir.
            found = await session.execute(
                select(models.c.status, models.c.kind)
                .where(models.c.id.in_(wanted.ids()))
                .order_by(models.c.id)
                .with_for_update(read=True)
            )
            check_models(task_type, wanted, [(row.status, row.kind) for row in found])
            row = (await session.execute(_upsert(actor, task_type, wanted))).one_or_none()
            if row is None:
                # Kural zaten böyle. Satır bu transaction'da kilitli, silinmiş olamaz.
                same = select(routing_rules).where(routing_rules.c.task_type == task_type)
                return _rule((await session.execute(same)).one()), False
            created = row.old_primary is None
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="routing_rule.created" if created else "routing_rule.updated",
                target_type="routing_rule",
                target_id=task_type,
                before=None if created else _audited(RuleModels(row.old_primary, row.old_fallback)),
                after=_audited(wanted),
            )
            return _rule(row), created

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
                before=_audited(RuleModels(row.primary_model_id, row.fallback_model_id)),
            )


def _upsert(actor: Actor, task_type: str, wanted: RuleModels) -> ReturningInsert[Any]:
    """Kural yoksa ekler, farklıysa değiştirir, aynıysa satır dönmez.

    Eski değeri de aynı komut döner (RETURNING old, PostgreSQL 18). Ayrı sorguyla okunsaydı
    araya giren bir istek yüzünden denetim kaydına yanlış değer yazılabilirdi.
    """
    values = {
        "primary_model_id": wanted.primary_model_id,
        "fallback_model_id": wanted.fallback_model_id,
        "updated_by": actor.user_id,
        "updated_at": func.now(),
    }
    return (
        insert(routing_rules)
        .values(id=uuid.uuid4(), task_type=task_type, **values)
        .on_conflict_do_update(
            index_elements=[routing_rules.c.task_type],
            set_=values,
            # Yedek boş olabilir. Düz eşitsizlik (<>) boş değerde değişikliği görmezdi.
            where=or_(
                routing_rules.c.primary_model_id.is_distinct_from(wanted.primary_model_id),
                routing_rules.c.fallback_model_id.is_distinct_from(wanted.fallback_model_id),
            ),
        )
        .returning(
            routing_rules,
            literal_column("old.primary_model_id", UUID(as_uuid=True)).label("old_primary"),
            literal_column("old.fallback_model_id", UUID(as_uuid=True)).label("old_fallback"),
        )
    )


def _rule(row: Row[Any]) -> ManagedRule:
    return ManagedRule(
        task_type=row.task_type,
        primary_model_id=row.primary_model_id,
        fallback_model_id=row.fallback_model_id,
        updated_by=row.updated_by,
        updated_at=row.updated_at,
    )


def _audited(rule: RuleModels) -> dict[str, str | None]:
    fallback = rule.fallback_model_id
    return {
        "primary_model_id": str(rule.primary_model_id),
        "fallback_model_id": None if fallback is None else str(fallback),
    }
