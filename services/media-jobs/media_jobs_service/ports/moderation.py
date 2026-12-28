"""Yüklenen görsel içerik denetiminden geçiyor mu? Gerçek hali adapters/moderation.py (#368)."""

from typing import Protocol

from media_jobs_service.domain.image_file import ContentType


class ModerationBlockedError(Exception):
    """Görsel içerik kuralına takıldı (422 content_blocked)."""


class SelfHarmBlockedError(ModerationBlockedError):
    """Kendine zarar verme konusunda takıldı (422 content_blocked_self_harm).

    Kullanıcıya konusu söylenen tek engel bu, çünkü yanında destek hattının numarası çıkıyor.
    """


class ModerationUnavailableError(Exception):
    """Denetim cevap vermedi, görsel denetlenemedi (503 moderation_unavailable).

    UnavailableError'dan türemez: api/uploads.py onu 503 service_unavailable'a çeviriyor, bu hata
    ayrı bir kodla dönmeli.
    """


class Moderation(Protocol):
    async def check(self, content_type: ContentType, content: bytes) -> None:
        """Görsel denetimden geçmezse ModerationBlockedError çıkar.

        Denetime temizlenmiş görselin baytları gider, kullanıcının yüklediği ham dosya değil.
        Temizlik piksellere dokunmuyor, yalnızca EXIF'i ve dosyaya eklenmiş baytları atıyor.

        Metinde kesinti isteği geçiriyor, burada geçirmiyor: denetlenmemiş bir görseli modele
        göndermektense yüklemeyi reddetmeyi seçtim. Kesintide ModerationUnavailableError çıkar.
        """
        ...
