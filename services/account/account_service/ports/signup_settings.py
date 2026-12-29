"""Üyeliğin kime açık olduğu. Gerçek hali adapters/signup_settings.py'de."""

from typing import Protocol

from account_service.domain.block import Actor
from account_service.domain.signup import SignupRule


class SignupRuleReader(Protocol):
    async def read(self) -> SignupRule:
        """Her istekte yeniden okunur, bu yüzden değişiklik hemen geçerli olur."""
        ...


class SignupRuleStore(SignupRuleReader, Protocol):
    async def change(self, actor: Actor, rule: SignupRule) -> None:
        """Kuralı değiştirir ve işlem geçmişine yazar. Kural aynıysa bir şey yazmaz."""
        ...
