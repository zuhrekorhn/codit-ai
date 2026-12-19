"""Kullanım senaryoları: modele gitmeden önce yer ayırmak ve ayrılan yeri geri vermek."""

import uuid

from billing_service.domain.reservation import (
    Reservation,
    ReservationRequest,
    ReservationSource,
)
from billing_service.ports.reservations import Reservations


class ReserveCredit:
    def __init__(self, reservations: Reservations) -> None:
        self._reservations = reservations

    async def open(self, request: ReservationRequest) -> Reservation:
        return await self._reservations.open(request)

    async def cancel(self, source: ReservationSource, ref_id: uuid.UUID) -> None:
        await self._reservations.cancel(source, ref_id)
