"""billing'in kredi çevirisi ucunun istemcisi (billing.yaml, /internal/quotes)."""

import logging

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, Field, ValidationError

from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

PATH = "/internal/quotes"


class _Quote(BaseModel):
    estimated_millicredits: int = Field(ge=0, strict=True)


class BillingQuotes:
    """client media-jobs'un servis token'ını taşıyan ServiceClient olmalıdır."""

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def to_millicredits(self, cost: int) -> int:
        try:
            # Uç hiçbir şey yazmaz, tekrar denemek güvenli.
            response = await self._client.post(PATH, json={"estimated_cost": cost})
        except ServiceTokenError as error:
            logger.error("billing.token_refused")
            raise UnavailableError(self._client.service) from error
        except ServiceUnavailableError as error:
            raise UnavailableError(self._client.service) from error
        if response.status_code != 200:
            logger.error("billing.quote_refused", extra={"status": response.status_code})
            raise UnavailableError(self._client.service)
        try:
            return _Quote.model_validate_json(response.content).estimated_millicredits
        except ValidationError:
            logger.error("billing.quote_unreadable")
            raise UnavailableError(self._client.service) from None
