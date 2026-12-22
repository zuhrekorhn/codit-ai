"""Admin'in yönettiği sistem promptu sürümleri. Gerçek hali adapters/managed_prompts.py'de."""

from typing import Protocol

from model_service.domain.managed_model import Actor
from model_service.domain.system_prompt import PromptVersion


class ManagedPrompts(Protocol):
    async def all(self) -> list[PromptVersion]:
        """Bütün sürümler, yeniden eskiye."""
        ...

    async def one(self, number: int) -> PromptVersion:
        """Sürüm yoksa PromptNotFoundError fırlatır."""
        ...

    async def create(
        self,
        actor: Actor,
        text: str,
        search_text: str | None,
        image_text: str | None,
        note: str,
    ) -> PromptVersion:
        """Sürümü bir sonraki numarayla kaydeder, yayına almaz. Metinler denetlenmiş gelir.

        Numara ve denetim kaydı aynı kilidin ve transaction'ın içinde yazılır.
        """
        ...

    async def note_eval(self, actor: Actor, number: int, eval_note: str) -> PromptVersion:
        """Soru setinin notunu yazar. Sürüm yayına girdiyse EvalLockedError fırlatır."""
        ...

    async def publish(self, actor: Actor, number: int) -> PromptVersion:
        """Sürümü yayına alır. Denetim (check_publishable) yazmayla aynı kilidin içindedir."""
        ...
