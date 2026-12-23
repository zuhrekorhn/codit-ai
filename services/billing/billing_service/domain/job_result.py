"""Biten işin sonucu: ne kadar tuttuğu ve kullanıcıdan düşülüp düşülmeyeceği."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from billing_service.domain.reservation import MediaKind, ReservationSource


@dataclass(frozen=True)
class SiteCost:
    """model'in kullanıcının mesajı için arkada yaptığı isteğin tutarı, USD mikro-cent.

    Kimin mesajı olduğu bilinmez ve kredisi düşmez. Yalnızca sitenin günlük toplamına sayılır.
    """

    ref_id: uuid.UUID
    cost: int
    occurred_at: datetime


@dataclass(frozen=True)
class JobResult:
    """workspace_id üyede, trial_session_id misafirde doludur. Tutarlar USD mikro-cent.

    kind yalnızca medya işinde doludur.
    """

    source: ReservationSource
    ref_id: uuid.UUID
    workspace_id: uuid.UUID | None
    trial_session_id: uuid.UUID | None
    is_completed: bool
    cost: int
    platform_cost: int
    cost_unknown: bool
    occurred_at: datetime
    kind: MediaKind | None = None

    @property
    def reported_cost(self) -> int:
        return self.cost + self.platform_cost

    def counted_cost(self, estimated_cost: int, *, was_cancelled: bool) -> int:
        """Günlük frende sayılacak tutar.

        Harcama öğrenilemediyse tahmin de hesaba katılır, yoksa fren eksik sayardı. İptal edilen
        işte modele gidilmemiştir, tahmin sayılmaz.
        """
        if self.cost_unknown and not was_cancelled:
            return max(estimated_cost, self.reported_cost)
        return self.reported_cost
