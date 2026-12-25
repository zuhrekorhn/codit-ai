"""model servisinin /internal/media uçlarının istemcisi (model.yaml, estimateMediaCost ve
reportMediaKeyFailure)."""

import logging
import uuid
from collections.abc import Mapping
from typing import Any, Literal

import httpx2
from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from media_jobs_service.domain.job import PriceCopy
from media_jobs_service.ports.media_costs import MediaCost, ModelNotAvailableError
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

PATH = "/internal/media/estimate"
KEY_FAILURES_PATH = "/internal/media/key-failures"


class _MediaCost(BaseModel):
    model_id: uuid.UUID
    gateway_model_name: str
    key_id: uuid.UUID | None = None
    size: str
    width: int
    height: int
    pricing: Literal["token", "unit"]
    input_per_mtok: int | None
    output_per_mtok: int | None
    unit: Literal["image"] | None
    unit_price: int | None
    expected_output_tokens: int | None
    typical_input_tokens: int | None
    estimated_cost: int
    typical_cost: int


class ModelMediaCosts:
    """client media-jobs'un servis token'ını taşıyan ServiceClient olmalıdır."""

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def estimate(
        self,
        model_id: uuid.UUID | None,
        options: Mapping[str, str],
        prompt_bytes: int | None,
        conversation_id: uuid.UUID | None = None,
    ) -> MediaCost:
        body: dict[str, Any] = {
            "kind": "image",
            "model_id": None if model_id is None else str(model_id),
            "options": dict(options),
        }
        if prompt_bytes is not None:
            body["prompt_bytes"] = prompt_bytes
        if conversation_id is not None:
            body["conversation_id"] = str(conversation_id)
        try:
            # Süreyi çağıran koyar (createJob'un son tarihi). Tekrarlar o süreyi yerdi.
            response = await self._client.post(PATH, json=body, retry=False)
        except ServiceTokenError as error:
            logger.error("model.token_refused")
            raise UnavailableError(self._client.service) from error
        except ServiceUnavailableError as error:
            raise UnavailableError(self._client.service) from error
        if response.status_code == 200:
            return self._cost(response.content)
        code = _problem_code(response)
        if response.status_code == 422 and code == "model_not_available":
            raise ModelNotAvailableError
        # Yetki ya da kod hatası. Kullanıcı bunu düzeltemez, ona 503 döner.
        logger.error(
            "model.media_estimate_refused", extra={"status": response.status_code, "code": code}
        )
        raise UnavailableError(self._client.service)

    def _cost(self, content: bytes) -> MediaCost:
        try:
            cost = _MediaCost.model_validate_json(content)
        except ValidationError as error:
            logger.error("model.media_estimate_unreadable", extra={"errors": error.error_count()})
            raise UnavailableError(self._client.service) from None
        if not _price_complete(cost):
            logger.error("model.media_estimate_unreadable", extra={"pricing": cost.pricing})
            raise UnavailableError(self._client.service)
        return MediaCost(
            model_id=cost.model_id,
            gateway_model_name=cost.gateway_model_name,
            size=cost.size,
            width=cost.width,
            height=cost.height,
            price=PriceCopy(
                pricing=cost.pricing,
                input_per_mtok=cost.input_per_mtok,
                output_per_mtok=cost.output_per_mtok,
                unit=cost.unit,
                unit_price=cost.unit_price,
                expected_output_tokens=cost.expected_output_tokens,
                typical_input_tokens=cost.typical_input_tokens,
                estimated_cost=cost.estimated_cost,
                typical_cost=cost.typical_cost,
            ),
            key_id=cost.key_id,
        )


class ModelKeyFaults:
    """Reddedilen anahtarı model'e bildirir (ports/key_faults.py)."""

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def report(self, key_id: uuid.UUID, gateway_model_name: str, status: int) -> None:
        body = {
            "key_id": str(key_id),
            "gateway_model_name": gateway_model_name,
            "status": status,
        }
        refused: int | str
        try:
            response = await self._client.post(KEY_FAILURES_PATH, json=body, retry=False)
            if response.is_success:
                return
            refused = response.status_code
        except (ServiceTokenError, ServiceUnavailableError) as error:
            refused = type(error).__name__
        logger.warning(
            "model.key_failure_not_reported", extra={"key_id": str(key_id), "reason": refused}
        )


def _price_complete(cost: _MediaCost) -> bool:
    """Fiyat türünün alanları dolu, diğerininki boş mu? Tablonun kuralı da bunu ister
    (ck_tbl_media_jobs_pricing_fields)."""
    token = (
        cost.input_per_mtok,
        cost.output_per_mtok,
        cost.expected_output_tokens,
        cost.typical_input_tokens,
    )
    unit = (cost.unit, cost.unit_price)
    if cost.pricing == "token":
        return all(value is not None for value in token) and all(value is None for value in unit)
    return all(value is not None for value in unit) and all(value is None for value in token)


def _problem_code(response: httpx2.Response) -> str | None:
    """4xx cevabın hata kodu. Okunamıyorsa None."""
    if not 400 <= response.status_code < 500:
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    code = body.get("code") if isinstance(body, dict) else None
    return code if isinstance(code, str) else None
