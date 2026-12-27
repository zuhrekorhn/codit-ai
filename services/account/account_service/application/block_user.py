"""Kullanım senaryoları: yönetici üyeyi engeller ya da engelini kaldırır, engel giriş sistemine
işlenir."""

import logging
import uuid

from account_service.domain.block import Actor, BlockReason, BlockState, SelfBlockError
from account_service.ports.blocks import UserBlocks
from account_service.ports.identities import IdentityAccess, IdentityProviderUnavailableError

logger = logging.getLogger(__name__)

# Worker'ın bir turda denediği en fazla üye.
APPLY_BATCH = 20


class ApplyBlocks:
    """İşlenmemiş engelleri giriş sistemine işler. account-worker dakikada bir çağırır."""

    def __init__(self, blocks: UserBlocks, identities: IdentityAccess) -> None:
        self._blocks = blocks
        self._identities = identities

    async def __call__(self) -> bool:
        """Biri bile işlenemezse False döner, worker turu başarılı saymaz."""
        applied = [await self.apply(user_id) for user_id in await self._blocks.waiting(APPLY_BATCH)]
        return all(applied)

    async def apply(self, user_id: uuid.UUID) -> bool:
        """Giriş sistemi cevap vermezse engel beklemede kalır, sonraki tur yeniden dener."""
        try:
            await self._blocks.apply(user_id, self._save)
        except IdentityProviderUnavailableError:
            logger.warning("account.block_not_applied", extra={"user_id": str(user_id)})
            return False
        return True

    async def _save(self, subject: str, is_blocked: bool) -> None:
        if is_blocked:
            await self._identities.close(subject)
        else:
            await self._identities.reopen(subject)


class BlockUser:
    def __init__(self, blocks: UserBlocks, apply_blocks: ApplyBlocks) -> None:
        self._blocks = blocks
        self._apply_blocks = apply_blocks

    async def block(self, actor: Actor, user_id: uuid.UUID, reason: BlockReason) -> BlockState:
        return await self._change(actor, user_id, reason)

    async def unblock(self, actor: Actor, user_id: uuid.UUID) -> BlockState:
        return await self._change(actor, user_id, None)

    async def _change(
        self, actor: Actor, user_id: uuid.UUID, reason: BlockReason | None
    ) -> BlockState:
        if user_id == actor.user_id:
            raise SelfBlockError
        await self._blocks.change(actor, user_id, reason)
        await self._apply_blocks.apply(user_id)
        return await self._blocks.state(user_id)
