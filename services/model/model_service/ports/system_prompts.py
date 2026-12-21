"""Yayındaki sistem promptu. Gerçek hali adapters/system_prompts.py'de (PostgreSQL)."""

from typing import Protocol

from model_service.domain.system_prompt import SystemPrompt


class LivePrompt(Protocol):
    async def live(self) -> SystemPrompt | None:
        """Şu an yayında olan sürüm. Hiç yayın yoksa None."""
        ...
