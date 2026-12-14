"""Admin'in yönettiği kurallar. Gerçek hali adapters/managed_rules.py'de (PostgreSQL)."""

from typing import Protocol

from model_service.domain.managed_model import Actor
from model_service.domain.managed_rule import ManagedRule


class ManagedRules(Protocol):
    async def all(self) -> list[ManagedRule]:
        """Bütün kurallar, görev türüne göre sıralı."""
        ...

    async def delete(self, actor: Actor, task_type: str) -> None:
        """Kuralı siler ve denetim kaydını aynı transaction'da yazar.

        Kural yoksa RuleNotFoundError fırlatır.
        """
        ...
