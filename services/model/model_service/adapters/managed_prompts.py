"""Admin'in yönettiği sistem promptu sürümlerinin PostgreSQL'deki hali (ports/managed_prompts.py).

Kaydetme, not yazma ve yayına alma aynı advisory lock'u alır. Böylece numara boşluksuz artar,
"zaten yayında" denetimi ile yayın satırı arasında başka bir yayın araya giremez ve denetim
kaydındaki önceki sürüm doğru olur.
"""

import uuid
from typing import Any

from codit_platform.audit import write_audit_log
from sqlalchemy import Row, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import audit_logs, system_prompt_publications, system_prompts
from model_service.domain.managed_model import Actor
from model_service.domain.system_prompt import (
    PromptNotFoundError,
    PromptVersion,
    check_eval_editable,
    check_publishable,
    version_label,
)

# Kilidin anahtarı. Değeri önemli değil, bu servisin başka bir advisory lock'uyla çakışmasın yeter.
LOCK_KEY = 344_001
_LOCK = text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=LOCK_KEY)

_pubs = system_prompt_publications
_LIVE = select(_pubs.c.version).order_by(_pubs.c.id.desc()).limit(1).scalar_subquery()
_HISTORY = (
    select(_pubs.c.version, func.max(_pubs.c.published_at).label("last_published_at"))
    .group_by(_pubs.c.version)
    .subquery()
)
_VERSIONS = select(
    system_prompts,
    (system_prompts.c.version == _LIVE).label("is_live"),
    _HISTORY.c.last_published_at,
).outerjoin(_HISTORY, _HISTORY.c.version == system_prompts.c.version)


class SqlManagedPrompts:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def all(self) -> list[PromptVersion]:
        query = _VERSIONS.order_by(system_prompts.c.version.desc())
        async with AsyncSession(self._engine) as session:
            return [_version(row) for row in await session.execute(query)]

    async def one(self, number: int) -> PromptVersion:
        async with AsyncSession(self._engine) as session:
            return await _one(session, number)

    async def create(
        self,
        actor: Actor,
        text: str,
        search_text: str | None,
        image_text: str | None,
        note: str,
    ) -> PromptVersion:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(_LOCK)
            last = await session.scalar(select(func.max(system_prompts.c.version)))
            number = (last or 0) + 1
            await session.execute(
                insert(system_prompts).values(
                    version=number,
                    text=text,
                    search_text=search_text,
                    image_text=image_text,
                    note=note,
                    created_by=actor.user_id,
                )
            )
            await _audit(session, actor, "system_prompt.created", number, None, {"note": note})
            return await _one(session, number)

    async def note_eval(self, actor: Actor, number: int, eval_note: str) -> PromptVersion:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(_LOCK)
            prompt = await _one(session, number)
            check_eval_editable(prompt)
            await session.execute(
                update(system_prompts)
                .where(system_prompts.c.version == number)
                .values(eval_note=eval_note)
            )
            before = {"eval_note": prompt.eval_note}
            await _audit(
                session, actor, "system_prompt.eval_noted", number, before, {"eval_note": eval_note}
            )
            return await _one(session, number)

    async def publish(self, actor: Actor, number: int) -> PromptVersion:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(_LOCK)
            prompt = await _one(session, number)
            check_publishable(prompt)
            previous = await session.scalar(select(_LIVE))
            await session.execute(insert(_pubs).values(version=number, published_by=actor.user_id))
            before = None if previous is None else {"version": version_label(previous)}
            after = {"version": prompt.version}
            await _audit(session, actor, "system_prompt.published", number, before, after)
            return await _one(session, number)


async def _one(session: AsyncSession, number: int) -> PromptVersion:
    row = (await session.execute(_VERSIONS.where(system_prompts.c.version == number))).one_or_none()
    if row is None:
        raise PromptNotFoundError
    return _version(row)


async def _audit(
    session: AsyncSession,
    actor: Actor,
    action: str,
    number: int,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    await write_audit_log(
        session,
        audit_logs,
        actor_user_id=actor.user_id,
        actor_roles=actor.roles,
        action=action,
        target_type="system_prompt",
        target_id=version_label(number),
        before=before,
        after=after,
    )


def _version(row: Row[Any]) -> PromptVersion:
    created_by: uuid.UUID | None = row.created_by
    return PromptVersion(
        number=row.version,
        text=row.text,
        search_text=row.search_text,
        image_text=row.image_text,
        note=row.note,
        eval_note=row.eval_note,
        created_by=created_by,
        created_at=row.created_at,
        is_live=bool(row.is_live),
        was_live=row.last_published_at is not None,
        last_published_at=row.last_published_at,
    )
