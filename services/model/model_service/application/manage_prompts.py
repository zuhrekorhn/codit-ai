"""Admin'in sistem promptunun sürümlerini yönetmesi."""

from collections.abc import Callable
from datetime import UTC, datetime

from model_service.domain.managed_model import Actor, InvalidFieldError
from model_service.domain.system_prompt import (
    BlankPromptError,
    PromptVersion,
    SystemPrompt,
    checked_image_text,
    checked_search_text,
    checked_text,
    with_search,
)
from model_service.ports.managed_prompts import ManagedPrompts


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ManagePrompts:
    def __init__(
        self, prompts: ManagedPrompts, *, clock: Callable[[], datetime] = _utc_now
    ) -> None:
        self._prompts = prompts
        self._clock = clock

    async def all(self) -> list[PromptVersion]:
        return await self._prompts.all()

    async def one(self, number: int) -> PromptVersion:
        return await self._prompts.one(number)

    async def text_to_try(self, number: int, *, web_search: bool) -> str:
        """Denemede modele gidecek metin. Arama isteniyorsa arama bölümü de eklenir."""
        version = await self._prompts.one(number)
        prompt = SystemPrompt(version.version, version.text, version.search_text)
        if not web_search:
            return prompt.text
        if prompt.search_text is None:
            raise InvalidFieldError("web_search")
        return with_search(prompt, self._clock()).text

    async def create(
        self,
        actor: Actor,
        text: str,
        search_text: str | None,
        image_text: str | None,
        note: str,
    ) -> PromptVersion:
        try:
            text = checked_text(text)
        except BlankPromptError:
            raise InvalidFieldError("text") from None
        search_text = checked_search_text(search_text)
        image_text = checked_image_text(image_text)
        return await self._prompts.create(
            actor, text, search_text, image_text, _filled(note, "note")
        )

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
