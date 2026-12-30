"""Engellenen isteklerin kaydı. Gerçek hali adapters/moderation_blocks.py'de (PostgreSQL)."""

from collections.abc import Sequence
from typing import Protocol

from model_service.domain.moderation_block import BlockedRequest, BlockFilter, BlockPosition
from model_service.domain.moderation_decision import ModerationDecision


class ModerationBlocks(Protocol):
    async def write(self, channel: str, decision: ModerationDecision) -> None:
        """Engellenen isteği kaydeder.

        Kişi, çalışma alanı ve metin yazılmaz. Satırda konu, kademe, puan, eşik, sağlayıcı sürümü ve
        zaman kalır.

        Yazma başarısız olursa hata fırlatmaz. Kaydın tutulamaması isteğin geçmesine ya da
        durmasına yol açmamalı, karar zaten verilmiştir.
        """
        ...


class BlockedRequests(Protocol):
    """Yöneticinin okuduğu taraf. Denetim çağrısı buna bağlı değildir, o yalnızca yazar."""

    async def latest(
        self, wanted: BlockFilter, after: BlockPosition | None, limit: int
    ) -> Sequence[BlockedRequest]:
        """En yeniden eskiye en fazla limit satır. after verilirse ondan sonrakiler gelir."""
        ...
