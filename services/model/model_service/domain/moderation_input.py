"""Denetime giren içerik ve denetimden dönen puanlar (#368)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModerationImage:
    """Denetlenecek görsel. Baytları çağıran servis gönderir, bu servis dosya deposuna gitmez."""

    content_type: str
    data: bytes


@dataclass(frozen=True)
class ModerationScores:
    """Konu başına puan ve puanı veren model.

    Puanlar bizim konu adlarımızla gelir; sağlayıcının kategori adlarını adaptör eşler
    (adapters/litellm_moderation.py).
    """

    by_topic: dict[str, float]
    provider_version: str


class ModerationUnavailableError(Exception):
    """Denetim servisi cevap vermedi ya da cevabı okunamadı."""
