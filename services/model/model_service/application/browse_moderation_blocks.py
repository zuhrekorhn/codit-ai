"""Yöneticinin engellenen istekleri sayfa sayfa okuması."""

from collections.abc import Sequence
from dataclasses import dataclass

from model_service.domain.moderation_block import BlockedRequest, BlockFilter, BlockPosition
from model_service.ports.moderation_blocks import BlockedRequests


@dataclass(frozen=True)
class BlockPage:
    items: Sequence[BlockedRequest]
    # Sonraki sayfa bu satırdan sonra başlar. None: liste bitti.
    next: BlockPosition | None


class BrowseModerationBlocks:
    def __init__(self, blocks: BlockedRequests) -> None:
        self._blocks = blocks

    async def page(
        self, wanted: BlockFilter, *, after: BlockPosition | None, limit: int
    ) -> BlockPage:
        # Bir fazlası istenir. Gelirse arkada en az bir sayfa daha vardır.
        found = await self._blocks.latest(wanted, after, limit + 1)
        items = found[:limit]
        has_more = len(found) > limit
        return BlockPage(
            items, BlockPosition(items[-1].blocked_at, items[-1].id) if has_more else None
        )
