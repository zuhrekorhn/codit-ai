"""Görselin modeli, boyutu ve fiyat kopyası model servisinden (model.yaml, estimateMediaCost).

Gerçek hali adapters/model_media_costs.py'de.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from media_jobs_service.domain.job import PriceCopy


class ModelNotAvailableError(Exception):
    """Görsel bu modelle üretilemez (422 model_not_available). Nedeni model'in log'unda."""


@dataclass(frozen=True)
class MediaCost:
    model_id: uuid.UUID
    gateway_model_name: str
    size: str
    width: int
    height: int
    price: PriceCopy
    # Sağlayıcı anahtarının kimliği, anahtarın kendisi değil. Bilinmiyorsa None.
    key_id: uuid.UUID | None = None


class MediaCosts(Protocol):
    async def estimate(
        self,
        model_id: uuid.UUID | None,
        options: Mapping[str, str],
        prompt_bytes: int | None,
        conversation_id: uuid.UUID | None = None,
    ) -> MediaCost:
        """model_id boşsa görselin varsayılan modeli seçilir. İstek tekrar denenmez, süreyi
        çağıran koyar. ModelNotAvailableError ya da UnavailableError verebilir."""
        ...
