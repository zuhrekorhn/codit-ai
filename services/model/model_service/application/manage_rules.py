"""Admin'in yönlendirme kurallarını yönetmesi."""

from model_service.domain.managed_model import Actor
from model_service.domain.managed_rule import ManagedRule, RuleModels, check_deletable
from model_service.ports.managed_rules import ManagedRules


class ManageRules:
    def __init__(self, rules: ManagedRules) -> None:
        self._rules = rules

    async def all(self) -> list[ManagedRule]:
        return await self._rules.all()

    async def put(
        self, actor: Actor, task_type: str, wanted: RuleModels
    ) -> tuple[ManagedRule, bool]:
        return await self._rules.put(actor, task_type, wanted)

    async def delete(self, actor: Actor, task_type: str) -> None:
        check_deletable(task_type)
        await self._rules.delete(actor, task_type)
