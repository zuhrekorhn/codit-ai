"""Modele gitmeden önce ayrılan yer. Kurallar contracts/openapi/billing.yaml'ın başında."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

ReservationSource = Literal["chat", "media"]
MediaKind = Literal["image", "video"]

# İşin süre sınırından sonra, sonucun olayla gelmesi için beklenen pay.
GRACE = timedelta(minutes=10)
SPENDING_TIMEZONE = ZoneInfo("Europe/Istanbul")


class InsufficientCreditError(Exception):
    """Kullanılabilir kredi tahmini maliyeti karşılamıyor. Tutarlar USD mikro-cent."""

    def __init__(self, *, available_cost: int, required_cost: int) -> None:
        super().__init__()
        self.available_cost = available_cost
        self.required_cost = required_cost


class ReservationCancelledError(Exception):
    """Bu iş için ayrılan yer iptal edilmiş, yeniden açılmaz."""


class ReservationConflictError(Exception):
    """Aynı kimlik daha önce başka bir istekle gelmiş."""


@dataclass(frozen=True)
class ReservationRequest:
    """workspace_id üyede, trial_session_id misafirde doludur."""

    source: ReservationSource
    ref_id: uuid.UUID
    workspace_id: uuid.UUID | None
    trial_session_id: uuid.UUID | None
    kind: MediaKind | None
    estimated_cost: int
    max_duration_seconds: int

    def expires_at(self, opened_at: datetime) -> datetime:
        return opened_at + timedelta(seconds=self.max_duration_seconds) + GRACE


@dataclass(frozen=True)
class Reservation:
    """id kredi rezervinin kimliğidir. Misafirin kredisi olmadığı için onda boştur."""

    id: uuid.UUID | None
    expires_at: datetime


def spending_day(moment: datetime) -> date:
    """İşin günlük frende sayıldığı gün."""
    return moment.astimezone(SPENDING_TIMEZONE).date()
