"""Admin'in sistem promptunun sürümlerini yönetmesi."""

from model_service.domain.managed_model import Actor, InvalidFieldError
from model_service.domain.system_prompt import (
    BlankPromptError,
    PromptVersion,
    checked_search_text,
    checked_text,
)
from model_service.ports.managed_prompts import ManagedPrompts


class ManagePrompts:
    def __init__(self, prompts: ManagedPrompts) -> None:
        self._prompts = prompts

    async def all(self) -> list[PromptVersion]:
        return await self._prompts.all()

    async def one(self, number: int) -> PromptVersion:
        return await self._prompts.one(number)

    async def create(
        self, actor: Actor, text: str, search_text: str | None, note: str
    ) -> PromptVersion:
        try:
            text = checked_text(text)
        except BlankPromptError:
            raise InvalidFieldError("text") from None
        search_text = checked_search_text(search_text)
        return await self._prompts.create(actor, text, search_text, _filled(note, "note"))

    async def note_eval(self, actor: Actor, number: int, eval_note: str) -> PromptVersion:
        return await self._prompts.note_eval(actor, number, _filled(eval_note, "eval_note"))

    async def publish(self, actor: Actor, number: int) -> PromptVersion:
        return await self._prompts.publish(actor, number)


def _filled(value: str, field: str) -> str:
    """Yalnızca boşluktan oluşan not da boş sayılır."""
    value = value.strip()
    if not value:
        raise InvalidFieldError(field)
    return value
