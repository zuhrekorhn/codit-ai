"""Rezervler. Gerçek hali adapters/reservations.py'de (PostgreSQL)."""

from typing import Protocol

from billing_service.domain.reservation import Reservation, ReservationRequest


class Reservations(Protocol):
    async def open(self, request: ReservationRequest) -> Reservation:
        """Yer ayırır. Aynı istek tekrar gelirse yeni yer ayırmaz, ilk cevabı döner."""
        ...
