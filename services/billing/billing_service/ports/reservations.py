"""Rezervler. Gerçek hali adapters/reservations.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from billing_service.domain.reservation import (
    Reservation,
    ReservationRequest,
    ReservationSource,
)


class Reservations(Protocol):
    async def open(self, request: ReservationRequest) -> Reservation:
        """Yer ayırır. Aynı istek tekrar gelirse yeni yer ayırmaz, ilk cevabı döner."""
        ...

    async def cancel(self, source: ReservationSource, ref_id: uuid.UUID) -> None:
        """Ayrılan yeri geri verir. Kapanmış kayda dokunmaz.

        Kayıt henüz yoksa iptal izi bırakır, sonradan gelen rezerv isteği bu yüzden açılmaz.
        """
        ...
