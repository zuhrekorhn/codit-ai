"""Görsel isteği kontrolünün harcama olayı. Gerçek hali adapters/try_events.py'de (tbl_outbox)."""

from typing import Protocol

from model_service.domain.model_try import ModelTry


class RouteEvents(Protocol):
    async def record(self, attempt: ModelTry) -> None:
        """Biten kontrolün olayını yazar. Yazamazsa hata vermez, kullanıcının mesajı beklemesin."""
        ...
