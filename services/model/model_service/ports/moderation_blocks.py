"""Engellenen isteklerin kaydı. Gerçek hali adapters/moderation_blocks.py'de (PostgreSQL)."""

from typing import Protocol

from model_service.domain.moderation_decision import ModerationDecision


class ModerationBlocks(Protocol):
    async def write(self, channel: str, decision: ModerationDecision) -> None:
        """Engellenen isteği kaydeder.

        Kişi, çalışma alanı ve metin yazılmaz. Satırda konu, kademe, puan, sağlayıcı sürümü ve
        zaman kalır; satır kimseye bağlanamaz.

        Yazma başarısız olursa hata fırlatmaz. Kaydın tutulamaması isteğin geçmesine ya da
        durmasına yol açmamalı, karar zaten verilmiştir.
        """
        ...
