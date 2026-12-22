"""model'in görsel isteği kontrolü (ports/image_requests.py arayüzünün gerçek hali)."""

import logging
from collections.abc import Sequence

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from chat_service.adapters.model_service import messages_json
from chat_service.domain.history import HistoryMessage

logger = logging.getLogger(__name__)

# model son 8 mesaja bakar. Geçmişte mesajlar sırayla geldiği için tek sayıda mesaj hep
# kullanıcınınkiyle başlar, model bunu şart koşuyor.
SENT_MESSAGES = 9


class _Decision(BaseModel):
    drawing: str | None


class HttpImageRequests:
    """İstemci ayrıdır, çünkü bu kontrolün hataları cevap isteyen istemcinin devresini açmamalı."""

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def drawing(self, messages: Sequence[HistoryMessage]) -> str | None:
        body = {"messages": messages_json(messages[-SENT_MESSAGES:])}
        reason: int | str
        try:
            # Tekrar denenmez, kullanıcı cevabını bekliyor.
            response = await self._client.post(
                "/internal/completions/route", json=body, retry=False
            )
            if response.status_code == 200:
                return _Decision.model_validate_json(response.content).drawing
            reason = response.status_code
        except (ServiceUnavailableError, ServiceTokenError, ValidationError) as error:
            # Doğrulama hatasının metni tarifi taşıyabilir, yalnızca türü yazılır.
            reason = type(error).__name__
        logger.warning("model.image_request_unknown", extra={"reason": reason})
        return None
