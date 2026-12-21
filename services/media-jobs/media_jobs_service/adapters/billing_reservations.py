"""billing'in rezerv uçlarının istemcisi (billing.yaml, /internal/reservations)."""

import logging
import uuid
from typing import Any

import httpx2
from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError

from media_jobs_service.ports.reservations import (
    CreditRefusedError,
    ReservationCancelledError,
    WorkspaceClosedError,
)
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

PATH = "/internal/reservations"
# createJob 402 ve 429'da billing'in bu alanlarını aynen döner (media-jobs.yaml).
_REFUSAL_FIELDS = {402: ("available_cost", "required_cost"), 429: ("available_cost",)}


class BillingReservations:
    """İki istemci de media-jobs'un servis token'ını taşıyan ServiceClient olmalıdır.

    cancelling ayrıdır, okuma süresi kısadır. Rezerv uçları hata verip devreyi açınca iptaller de
    gönderilmezdi, oysa iptale en çok o anda ihtiyaç var.
    """

    def __init__(self, billing: ServiceClient, *, cancelling: ServiceClient) -> None:
        self._billing = billing
        self._cancelling = cancelling

    async def reserve(
        self,
        job_id: uuid.UUID,
        workspace_id: uuid.UUID,
        estimated_cost: int,
        max_duration_seconds: int,
    ) -> uuid.UUID:
        body = {
            "source": "media",
            "ref_id": str(job_id),
            "workspace_id": str(workspace_id),
            "trial_session_id": None,
            "kind": "image",
            "estimated_cost": estimated_cost,
            "max_duration_seconds": max_duration_seconds,
        }
        # Doğal anahtar (media, job_id) olduğu için tekrar güvenli. Süreyi çağıran keser.
        response = await self._post(self._billing, PATH, body, retry=True)
        if response.status_code != 200:
            raise self._refusal(response)
        try:
            return uuid.UUID(response.json()["reservation_id"])
        except (ValueError, TypeError, KeyError, AttributeError):
            # Üyenin rezervi her zaman kimlik taşır. Yoksa billing'de bir hata var.
            logger.error("billing.reservation_without_id")
            raise UnavailableError(self._billing.service) from None

    def _refusal(self, response: httpx2.Response) -> Exception:
        status = response.status_code
        problem = _problem(response)
        code = problem.get("code")
        if status in _REFUSAL_FIELDS and isinstance(code, str):
            fields = {name: problem.get(name) for name in _REFUSAL_FIELDS[status]}
            return CreditRefusedError(status, code, fields, response.headers.get("retry-after"))
        if code == "workspace_closed":
            return WorkspaceClosedError()
        if code == "reservation_cancelled":
            return ReservationCancelledError()
        # reservation_conflict da buraya düşer: aynı iş için gövde hep aynıdır, olmamalı.
        logger.error("billing.reserve_refused", extra={"status": status, "code": code})
        return UnavailableError(self._billing.service)

    async def cancel(self, job_id: uuid.UUID) -> None:
        body = {"source": "media", "ref_id": str(job_id)}
        response = await self._post(self._cancelling, f"{PATH}/cancel", body, retry=False)
        if response.status_code != 204:
            logger.warning("billing.cancel_refused", extra={"status": response.status_code})
            raise UnavailableError(self._cancelling.service)

    async def _post(
        self, client: ServiceClient, path: str, body: dict[str, Any], *, retry: bool
    ) -> httpx2.Response:
        try:
            return await client.post(path, json=body, retry=retry)
        except ServiceTokenError as error:
            logger.error("billing.token_refused")
            raise UnavailableError(client.service) from error
        except ServiceUnavailableError as error:
            raise UnavailableError(client.service) from error


def _problem(response: httpx2.Response) -> dict[str, Any]:
    """4xx cevabın problem gövdesi. Okunamıyorsa boş."""
    if not 400 <= response.status_code < 500:
        return {}
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}
