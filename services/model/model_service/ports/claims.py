"""Hangi mesaj için cevap üretildiğinin kaydı. Gerçek hali adapters/claims.py'de (Redis)."""

import uuid
from typing import Protocol


class ClaimsUnavailableError(Exception):
    """Kayda ulaşılamadı. Mesajın daha önce cevaplanıp cevaplanmadığı bilinmiyor."""


class CompletionClaims(Protocol):
    async def claim(self, message_id: uuid.UUID) -> bool:
        """Mesajı bu isteğe ayırır. Daha önce ayrıldıysa False döner.

        Aynı anda gelen isteklerden yalnızca biri True alır. Ayrılan mesaj geri bırakılmaz,
        cevap hatayla bitse bile aynı kimlikle ikinci cevap üretilmez.
        """
        ...
