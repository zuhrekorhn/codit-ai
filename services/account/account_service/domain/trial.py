"""Üye olmadan ücretsiz mesaj kuralları (ADR 0014; services/account/SCHEMA.md)."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

# Oturum ve misafir token'ı bu kadar yaşar. Oturum hesaba bağlanmış olsa da süre sonunda silinir.
TRIAL_SESSIONS_KEPT_FOR = timedelta(days=7)
# Ücretsiz hak bu saate göre gece yarısı yenilenir.
TRIAL_TIMEZONE = ZoneInfo("Europe/Istanbul")


class TrialClosedError(Exception):
    """Ücretsiz deneme ayardan kapatılmış."""


class BotCheckFailedError(Exception):
    """Ziyaretçinin bot olmadığı doğrulanamadı."""


@dataclass(frozen=True)
class TrialLimits:
    """Bir günde kaç ücretsiz mesaj atılabilir?"""

    per_device: int
    per_ip: int
    # Bütün ziyaretçilerin toplamı. Bot saldırısına karşı maliyet sigortasıdır.
    total: int


@dataclass(frozen=True)
class TrialUsage:
    """Bugün atılmış ücretsiz mesajlar."""

    device: int
    ip: int
    total: int


@dataclass(frozen=True)
class Visitor:
    """Ziyaretçiyi tanıdığımız hash'ler. Açık halleri hiçbir yere yazılmaz."""

    ip_hash: str
    device_hash: str


def messages_remaining(limits: TrialLimits, usage: TrialUsage) -> int:
    """Üç sınırdan en dar olanı geçerlidir."""
    left = (
        limits.per_device - usage.device,
        limits.per_ip - usage.ip,
        limits.total - usage.total,
    )
    return max(0, min(left))


def day_start(now: datetime) -> datetime:
    """now'ın içinde bulunduğu günün başlangıcı, İstanbul saatiyle gece yarısı."""
    return now.astimezone(TRIAL_TIMEZONE).replace(hour=0, minute=0, second=0, microsecond=0)


@dataclass(frozen=True)
class OpenedTrial:
    session_id: uuid.UUID
    token: str
    expires_at: datetime
    messages_remaining: int
