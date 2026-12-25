"""Reddedilen sağlayıcı anahtarının bildirilmesi. Gerçek hali adapters/model_media_costs.py'de."""

import uuid
from typing import Protocol


class KeyFaults(Protocol):
    async def report(self, key_id: uuid.UUID, gateway_model_name: str, status: int) -> None:
        """Sonraki görsel başka bir anahtarla gitsin diye bildirir. Ulaşmazsa log'a yazar, hata
        vermez: işin sonucu buna bağlı değildir."""
        ...
