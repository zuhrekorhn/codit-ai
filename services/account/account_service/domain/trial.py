"""Üye olmadan ücretsiz mesaj kuralları (ADR 0014; services/account/SCHEMA.md)."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

# Oturum ve misafir token'ı bu kadar yaşar. Oturum hesaba bağlanmış olsa da süre sonunda silinir.
TRIAL_SESSIONS_KEPT_FOR = timedelta(days=7)
# Ücretsiz hak bu saate göre gece yarısı yenilenir.
TRIAL_TIMEZONE = ZoneInfo("Europe/Istanbul")
# Bizim hatamızla yarım kalan bir cevap en fazla bu kadar yeniden denenir.
MAX_RETRIES = 2


class TrialClosedError(Exception):
    """Ücretsiz deneme ayardan kapatılmış."""


class TrialExhaustedError(Exception):
    """Bugünlük ücretsiz hak kalmadı."""


class TrialSessionNotFoundError(Exception):
    """Böyle bir deneme oturumu ya da yeniden denenecek bir mesaj yok."""


class TrialSessionClaimedError(Exception):
    """Oturum bir hesaba bağlanmış. Ziyaretçi artık üye olarak yazar."""


class MessageIdConflictError(Exception):
    """Aynı mesaj kimliği başka bir oturumda kullanılmış."""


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
class TrialSettings:
    """Yöneticinin panelden değiştirdiği misafir ayarı."""

    # Kapalıyken yeni oturum açılmaz ve hak kullanılmaz.
    is_open: bool
    limits: TrialLimits


@dataclass(frozen=True)
class TrialUsage:
    """Bugün atılmış ücretsiz mesajlar. Yeniden denemeler cihazda sayılmaz, diğerlerinde sayılır."""

    device: int
    ip: int
    total: int


@dataclass(frozen=True)
class Visitor:
    """Ziyaretçiyi tanıdığımız hash'ler. Açık halleri hiçbir yere yazılmaz."""

    ip_hash: str
    device_hash: str


@dataclass(frozen=True)
class TrialSession:
    session_id: uuid.UUID
    visitor: Visitor
    # Ziyaretçi üye olunca ya da giriş yapınca ikisi birlikte dolar.
    user_id: uuid.UUID | None
    claimed_at: datetime | None


@dataclass(frozen=True)
class TrialMessage:
    """Kullanılmış bir ücretsiz mesaj ya da onun yeniden denenmesi."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    retry_of: uuid.UUID | None = None


def messages_remaining(limits: TrialLimits, usage: TrialUsage) -> int:
    """Üç sınırdan en dar olanı geçerlidir."""
    return max(0, min(limits.per_device - usage.device, _shared_left(limits, usage)))


def can_retry(limits: TrialLimits, usage: TrialUsage) -> bool:
    """Yeniden deneme cihazın hakkını kullanmaz, ama bize yine maliyet çıkarır."""
    return _shared_left(limits, usage) > 0


def _shared_left(limits: TrialLimits, usage: TrialUsage) -> int:
    return min(limits.per_ip - usage.ip, limits.total - usage.total)


def day_start(now: datetime) -> datetime:
    """now'ın içinde bulunduğu günün başlangıcı, İstanbul saatiyle gece yarısı."""
    return now.astimezone(TRIAL_TIMEZONE).replace(hour=0, minute=0, second=0, microsecond=0)


@dataclass(frozen=True)
class OpenedTrial:
    session_id: uuid.UUID
    token: str
    expires_at: datetime
    messages_remaining: int
