"""model'in özetleme ucunun istemcisi (ports/summarizer.py arayüzünün gerçek hali)."""

import uuid
from collections.abc import Sequence

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from chat_service.adapters.model_service import messages_json
from chat_service.domain.history import HistoryMessage
from chat_service.ports.summarizer import SummaryDisabledError, SummaryUnavailableError

# model özeti 90 saniyede kendisi keser (contracts/openapi/model.yaml).
READ_SECONDS = 100.0


class _Summary(BaseModel):
    summary: str | None


class HttpSummarizer:
    """İstemci ayrıdır: süresi uzundur ve hataları sohbetin devresini açmamalı."""

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def summarize(self, model_id: uuid.UUID, messages: Sequence[HistoryMessage]) -> str:
        body = {"model_id": str(model_id), "messages": messages_json(messages)}
        try:
            response = await self._client.post(
                "/internal/completions/summarize", json=body, retry=False
            )
            if response.status_code != 200:
                raise SummaryUnavailableError(str(response.status_code))
            summary = _Summary.model_validate_json(response.content).summary
        except (ServiceUnavailableError, ServiceTokenError, ValidationError) as error:
            # Doğrulama hatasının metni özeti taşıyabilir, yalnızca türü yazılır.
            raise SummaryUnavailableError(type(error).__name__) from None
        if summary is None:
            raise SummaryDisabledError("disabled")
        return summary
