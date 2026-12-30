"""model'in içerik denetimi (ports/moderation.py arayüzünün gerçek hali, #368)."""

import base64
import logging

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from media_jobs_service.domain.image_file import ContentType
from media_jobs_service.ports.moderation import (
    ModerationBlockedError,
    ModerationUnavailableError,
    SelfHarmBlockedError,
)

logger = logging.getLogger(__name__)


class _Decision(BaseModel):
    is_allowed: bool
    topic: str | None = None


class ModelModeration:
    """İstemci ayrıdır, çünkü denetimin hataları görsel üretiminin devresini açmamalı."""

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def check(self, content_type: ContentType, content: bytes) -> None:
        image = {"content_type": content_type, "data": base64.b64encode(content).decode()}
        body = {"channel": "image_input", "text": None, "images": [image]}
        reason: int | str
        try:
            # Tekrar denenmez: kullanıcı yüklemenin bitmesini bekliyor ve görsel 5 MB'a kadar
            # olabiliyor, aynı gövdeyi ikinci kez göndermek beklemeyi ikiye katlardı.
            response = await self._client.post(
                "/internal/moderation-checks", json=body, retry=False
            )
            if response.status_code == 200:
                _raise_for(_Decision.model_validate_json(response.content))
                return
            reason = response.status_code
        except (ServiceUnavailableError, ServiceTokenError, ValidationError) as error:
            # Doğrulama hatasının metni isteğin gövdesini taşıyabilir, yalnızca türü yazılır.
            reason = type(error).__name__
        logger.warning("moderation.unavailable", extra={"reason": reason})
        raise ModerationUnavailableError


def _raise_for(decision: _Decision) -> None:
    """Kararı hataya çevirir.

    checked_topics'e bakmıyorum, yalnızca is_allowed'a bakıyorum. Boş liste burada kesinti
    demek değil: yönetici görsel kanalındaki konuları kapatırsa model hiç çağrı yapmadan
    "serbest" diyor ve listeyi boş döndürüyor. Kesintiyi topic'in boş olması söylüyor, çünkü
    gerçekten engellenen istekte model eşiği aşan konuyu yazıyor.
    """
    if decision.is_allowed:
        return
    if decision.topic is None:
        logger.warning("moderation.unavailable", extra={"reason": "outage"})
        raise ModerationUnavailableError
    if decision.topic == "self_harm":
        raise SelfHarmBlockedError
    raise ModerationBlockedError(decision.topic)
