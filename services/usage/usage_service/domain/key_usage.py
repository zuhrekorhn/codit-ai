"""Bir sağlayıcı anahtarının seçilen günlerdeki harcaması."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class KeyUsage:
    """Tutar USD mikro-cent. Anahtarın adını yalnızca model servisi bilir."""

    key_id: uuid.UUID
    total_cost: int
