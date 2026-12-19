"""Kullanım senaryosu: modele gitmeden önce yer ayırmak."""

from billing_service.domain.reservation import Reservation, ReservationRequest
from billing_service.ports.reservations import Reservations


class ReserveCredit:
    def __init__(self, reservations: Reservations) -> None:
        self._reservations = reservations

    async def __call__(self, request: ReservationRequest) -> Reservation:
        return await self._reservations.open(request)
