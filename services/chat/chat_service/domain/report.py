"""Kullanıcının bir cevabı şikâyet etmesi."""

from dataclasses import dataclass, field
from typing import Literal

ReportReason = Literal["inaccurate", "harmful", "offensive", "illegal", "refused", "other"]
MAX_NOTE_CHARS = 1000


class CannotReportError(Exception):
    """Mesaj şikâyet edilemez: soru, bitmemiş cevap ya da metni olmayan cevap."""


@dataclass(frozen=True)
class Report:
    reason: ReportReason
    # Kullanıcının kendi cümlesi. Log'a yazılmaz, bu yüzden repr'de görünmez.
    note: str | None = field(repr=False)
