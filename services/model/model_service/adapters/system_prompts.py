"""Sistem promptunun PostgreSQL'den okunması (ports/system_prompts.py arayüzünün gerçek hali)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import system_prompt_publications, system_prompts
from model_service.domain.system_prompt import SystemPrompt, version_label

# Yayındaki sürüm, id'si en büyük yayın satırıdır.
LIVE = (
    select(
        system_prompts.c.version,
        system_prompts.c.text,
        system_prompts.c.search_text,
        system_prompts.c.image_text,
    )
    .join(
        system_prompt_publications,
        system_prompt_publications.c.version == system_prompts.c.version,
    )
    .order_by(system_prompt_publications.c.id.desc())
    .limit(1)
)


class SqlLivePrompt:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def live(self) -> SystemPrompt | None:
        async with AsyncSession(self._engine) as session:
            row = (await session.execute(LIVE)).one_or_none()
        if row is None:
            return None
        return SystemPrompt(version_label(row.version), row.text, row.search_text, row.image_text)
