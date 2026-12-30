"""Yöneticinin okuduğu engel kayıtları (services/model/SCHEMA.md, tbl_moderation_blocks)."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class BlockedRequest:
    """Engellenen bir istek. Kişi, çalışma alanı ve metin hiç saklanmıyor."""

    id: int
    channel: str
    topic: str
    level: str
    score: float
    # Engellendiği andaki eşik. Bugünkü eşik başka olabilir.
    threshold: float
    provider_version: str
    blocked_at: datetime


@dataclass(frozen=True)
class BlockFilter:
    """None o süzgecin seçilmediğini söyler. since dahil, until hariç."""

    channel: str | None = None
    topic: str | None = None
    since: datetime | None = None
    until: datetime | None = None


@dataclass(frozen=True)
class BlockPosition:
    """Sayfanın kaldığı yer. Aynı anda yazılan satırları kimlik ayırır."""

    blocked_at: datetime
    id: int
