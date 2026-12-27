"""İstek içerik denetiminden geçiyor mu? Gerçek hali adapters/moderation.py dosyasında (#368)."""

from typing import Protocol

from chat_service.domain.moderation import ModerationVerdict


class Moderation(Protocol):
    async def check(self, text: str) -> ModerationVerdict:
        """Mesajın metni içerik denetiminden geçiyor mu?

        Yalnızca metne bakar. Eklenen görselin dosyası media-jobs'tadır, onu checkFiles denetler.

        Denetim cevap vermezse hata vermez, metin geçer (verdict.is_unavailable doğru olur).
        """
        ...
