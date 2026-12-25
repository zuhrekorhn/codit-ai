"""Bir isteğin tutarının anahtarlara bölünmesi. Tutarlar USD mikro-cent."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class KeyCost:
    """Bir anahtarın hesabından giden tutar. Kullanıcıdan alınmayan kısım da içindedir."""

    key_id: uuid.UUID
    cost: int


class KeyCosts:
    """Denemeler bittikçe tutarı isteğin gittiği anahtara yazar."""

    def __init__(self) -> None:
        self._spent: dict[uuid.UUID | None, int] = {}

    def settle(self, key_id: uuid.UUID | None, total: int) -> None:
        """total şimdiye kadarki toplamdır, daha önce yazılmayan kısmı bu anahtarındır."""
        self._spent = self._with_rest(key_id, total)

    def split(self, key_id: uuid.UUID | None, total: int) -> tuple[KeyCost, ...]:
        """total'ın dağılımı, kalanı key_id'ye yazılmış gibi. Kaydı olmayan anahtar yer almaz."""
        spent = self._with_rest(key_id, total)
        return tuple(KeyCost(key, cost) for key, cost in spent.items() if key is not None and cost)

    def _with_rest(self, key_id: uuid.UUID | None, total: int) -> dict[uuid.UUID | None, int]:
        rest = total - sum(self._spent.values())
        return self._spent | {key_id: self._spent.get(key_id, 0) + rest}
