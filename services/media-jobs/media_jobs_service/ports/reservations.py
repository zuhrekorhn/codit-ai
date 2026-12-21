"""billing'de işin tahmini tutarı kadar yer ayırma (billing.yaml, /internal/reservations).

Gerçek hali adapters/billing_reservations.py'de.
"""

import uuid
from typing import Protocol


class CreditRefusedError(Exception):
    """billing yer vermedi. fields cevabın gövdesindeki alanlardır, createJob onları aynen
    döner. Mesaj yalnızca koddur."""

    def __init__(
        self, status: int, code: str, fields: dict[str, int | None], retry_after: str | None
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.fields = fields
        self.retry_after = retry_after


class WorkspaceClosedError(Exception):
    """Hesap silinmiş, çalışma alanı kapatılmış."""


class ReservationCancelledError(Exception):
    """Bu işin rezervi daha önce iptal edilmiş. İşi kapatan taraf iptali kendisi gönderdi."""


class Reservations(Protocol):
    async def reserve(
        self,
        job_id: uuid.UUID,
        workspace_id: uuid.UUID,
        estimated_cost: int,
        max_duration_seconds: int,
    ) -> uuid.UUID:
        """Rezervin kimliğini döner. Aynı iş için tekrar zararsızdır. Yukarıdaki hatalardan
        birini ya da UnavailableError verebilir."""
        ...

    async def cancel(self, job_id: uuid.UUID) -> None:
        """Hiç başlamayan işin yerini geri verir. Tekrar zararsızdır. İstek tekrar denenmez,
        ulaşmazsa UnavailableError verir. Ulaşmayan rezerv süresi dolunca kapanır."""
        ...
