"""Kullanıcının bir cevabı şikâyet etmesi."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

ReportReason = Literal["inaccurate", "harmful", "offensive", "illegal", "refused", "other"]
MAX_NOTE_CHARS = 1000


class CannotReportError(Exception):
    """Mesaj şikâyet edilemez: soru, bitmemiş cevap ya da metni olmayan cevap."""


class ReportNotFoundError(Exception):
    """Böyle bir şikâyet yok ya da sohbetiyle birlikte silindi."""


@dataclass(frozen=True)
class Report:
    reason: ReportReason
    # Kullanıcının kendi cümlesi. Log'a yazılmaz, bu yüzden repr'de görünmez.
    note: str | None = field(repr=False)


@dataclass(frozen=True)
class StoredReport:
    """Yöneticinin gördüğü şikâyet. Mesajın içeriği burada yoktur."""

    message_id: uuid.UUID
    workspace_id: uuid.UUID
    model_id: uuid.UUID | None
    is_image: bool
    report: Report
    is_note_unreadable: bool
    created_at: datetime
    reviewed_at: datetime | None


@dataclass(frozen=True)
class ReportPosition:
    """Listenin kaldığı yer. Aynı anda gelen şikâyetleri kimlik ayırır."""

    created_at: datetime
    message_id: uuid.UUID


@dataclass(frozen=True)
class ReportCount:
    model_id: uuid.UUID | None
    reason: ReportReason
    count: int


@dataclass(frozen=True)
class Reviewer:
    """Şikâyete bakan yönetici. Denetim kaydına yazılır."""

    user_id: uuid.UUID
    roles: frozenset[str]
