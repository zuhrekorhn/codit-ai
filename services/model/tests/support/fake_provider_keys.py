"""Anahtar seçiminin bellekteki kayıtları."""

import uuid
from collections.abc import Collection, Mapping

from model_service.application.choose_key import KeyChooser
from model_service.domain.provider_key import KeyProvider, KeySlot, SavedKey


class InMemoryKeys:
    def __init__(self, *keys: tuple[KeySlot, SavedKey]) -> None:
        self.saved = dict(keys)

    async def live(self, provider: KeyProvider, model_id: uuid.UUID) -> Mapping[KeySlot, SavedKey]:
        return {slot: key for slot, key in self.saved.items() if slot.provider == provider}


class InMemoryRests:
    def __init__(self) -> None:
        self.rests: list[tuple[uuid.UUID, str | None]] = []

    async def resting(self, key_ids: Collection[uuid.UUID], model: str) -> Collection[uuid.UUID]:
        return [key for key in key_ids if {(key, None), (key, model)} & {*self.rests}]

    async def refused(self, key_ids: Collection[uuid.UUID]) -> Collection[uuid.UUID]:
        return [key for key in key_ids if (key, None) in self.rests]

    async def rest(self, key_id: uuid.UUID, model: str | None, seconds: int) -> None:
        self.rests.append((key_id, model))

    async def wake(self, key_id: uuid.UUID) -> None:
        self.rests = [rest for rest in self.rests if rest[0] != key_id]


def no_keys() -> KeyChooser:
    """Kayıtlı anahtar yokmuş gibi, model katalogdaki adıyla çağrılır."""
    return KeyChooser(InMemoryKeys(), InMemoryRests())
