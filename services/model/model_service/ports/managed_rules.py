"""Admin'in yönettiği kurallar. Gerçek hali adapters/managed_rules.py'de (PostgreSQL)."""

from typing import Protocol

from model_service.domain.managed_model import Actor
from model_service.domain.managed_rule import ManagedRule, RuleModels


class ManagedRules(Protocol):
    async def all(self) -> list[ManagedRule]:
        """Bütün kurallar, görev türüne göre sıralı."""
        ...

    async def put(
        self, actor: Actor, task_type: str, wanted: RuleModels
    ) -> tuple[ManagedRule, bool]:
        """Kuralı açar ya da değiştirir, ikinci değer kuralın yeni açılıp açılmadığıdır.

        Denetim kaydı aynı transaction'da yazılır. Kural zaten böyleyse hiçbir şey yazılmaz.
        Modeller yazma bitene kadar kilitli kalır, o sırada kapatılamazlar. Model yoksa ya da
        aktif değilse ModelNotActiveError, türü uymuyorsa KindMismatchError fırlatır.
        """
        ...

    async def delete(self, actor: Actor, task_type: str) -> None:
        """Kuralı siler ve denetim kaydını aynı transaction'da yazar.

        Kural yoksa RuleNotFoundError fırlatır.
        """
        ...
