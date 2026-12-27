"""model'in içerik denetimi (ports/moderation.py arayüzünün gerçek hali, #368)."""

import logging

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from chat_service.domain.moderation import ALLOWED, UNAVAILABLE, ModerationVerdict

logger = logging.getLogger(__name__)


class _Decision(BaseModel):
    is_allowed: bool
    topic: str | None = None
    checked_topics: list[str]


class ModelModeration:
    """İstemci ayrıdır, çünkü bu kontrolün hataları cevap isteyen istemcinin devresini açmamalı."""

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def check(self, text: str) -> ModerationVerdict:
        # Eklenen görsel buradan gitmiyor: dosyası media-jobs'ta, onu checkFiles denetliyor.
        body = {"channel": "text", "text": text}
        reason: int | str
        try:
            # Tekrar denenmez, kullanıcı cevabını bekliyor ve kesintide metin zaten geçiyor.
            response = await self._client.post(
                "/internal/moderation-checks", json=body, retry=False
            )
            if response.status_code == 200:
                return _verdict(_Decision.model_validate_json(response.content))
            reason = response.status_code
        except (ServiceUnavailableError, ServiceTokenError, ValidationError) as error:
            # Doğrulama hatasının metni kullanıcının isteğini taşıyabilir, yalnızca türü yazılır.
            reason = type(error).__name__
        logger.warning("moderation.unavailable", extra={"reason": reason})
        return UNAVAILABLE


def _verdict(decision: _Decision) -> ModerationVerdict:
    # Boş liste kesinti demek: model hiçbir konuya bakamamış. "Serbest" ile "bakılamadı" ancak
    # bu alandan ayrılıyor.
    if not decision.checked_topics:
        return UNAVAILABLE
    if decision.is_allowed:
        return ALLOWED
    return ModerationVerdict(is_allowed=False, topic=decision.topic, is_unavailable=False)
