"""Üye engelleri. Gerçek hali adapters/blocks.py'de."""

import uuid
from collections.abc import Awaitable, Callable
from typing import Protocol

from account_service.domain.block import Actor, BlockReason, BlockState


class UserBlocks(Protocol):
    async def change(self, actor: Actor, user_id: uuid.UUID, reason: BlockReason | None) -> None:
        """Üyeyi engeller, reason None ise engelini kaldırır. Değişikliği denetim kaydına yazar.

        Üye zaten o durumdaysa bir şey yapmaz. Üye yoksa UserNotFoundError, hesabını
        sildiyse AccountDeletedError, yönetici engelliyse ActorBlockedError verir.
        """
        ...

    async def state(self, user_id: uuid.UUID) -> BlockState: ...

    async def waiting(self, limit: int) -> tuple[uuid.UUID, ...]:
        """Engeli giriş sistemine henüz işlenmemiş üyeler."""
        ...

    async def apply(self, user_id: uuid.UUID, save: Callable[[str, bool], Awaitable[None]]) -> None:
        """Üyenin son durumunu save(giriş kimliği, engelli mi) ile işler ve işlendiğini yazar.

        Aynı üye için sırayla çalışır, böylece giriş sisteminde hep son karar kalır.
        """
        ...
