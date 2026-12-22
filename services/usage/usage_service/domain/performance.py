"""Kullanıcı isteklerinin cevap süresi ve hata nedenleri."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal

# Yöneticinin denemeleri ve soru setleri bu rapora girmez.
UserSource = Literal["chat", "media"]


class ReportTooSlowError(Exception):
    """Rapor süre sınırında hesaplanamadı. Daha kısa bir aralık seçilmeli."""


@dataclass(frozen=True)
class Speed:
    """Ölçülen isteklerin süresi. Ölçüm yoksa süreler None."""

    measured_count: int = 0
    # Yarısı bundan kısa sürdü.
    p50_ms: int | None = None
    # Yirmide biri bundan uzun sürdü.
    p95_ms: int | None = None


@dataclass(frozen=True, kw_only=True)
class ModelSpeed(Speed):
    model_id: uuid.UUID


@dataclass(frozen=True)
class FailureCount:
    """Aynı modelin aynı nedenle verdiği hatalar. Model seçilmeden oluşan hatada model_id None."""

    model_id: uuid.UUID | None
    error_code: str
    count: int


@dataclass(frozen=True)
class PerformanceRows:
    """Veritabanından gelen hali. Ölçümü olmayan gün ve tür yoktur."""

    totals: Mapping[UserSource, Speed]
    days: Mapping[tuple[date, UserSource], Speed]
    models: tuple[ModelSpeed, ...]
    failures: tuple[FailureCount, ...]
    cancelled_count: int


@dataclass(frozen=True)
class SpeedBySource:
    chat: Speed
    media: Speed


@dataclass(frozen=True, kw_only=True)
class DaySpeed(SpeedBySource):
    date: date


@dataclass(frozen=True)
class Performance:
    totals: SpeedBySource
    days: tuple[DaySpeed, ...]
    models: tuple[ModelSpeed, ...]
    failures: tuple[FailureCount, ...]
    cancelled_count: int
