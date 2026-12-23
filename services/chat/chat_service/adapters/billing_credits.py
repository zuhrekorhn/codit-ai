"""billing'in rezerv uçlarının istemcisi (billing.yaml, /internal/reservations)."""

import asyncio
import logging
import uuid
from typing import Any

import httpx2
from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from chat_service.domain.owner import Guest, Owner
from chat_service.ports.credits import (
    InsufficientCreditError,
    SpendingLimitedError,
    WorkspaceClosedError,
)

logger = logging.getLogger(__name__)

PATH = "/internal/reservations"
TODAY_PATH = "/internal/spending-limits/today"
# Kapanışta süren iptaller en fazla bu kadar beklenir. Yetişmeyeni rezervin süresi kapatır.
CLOSE_SECONDS = 3.0


class _TodaysLimits(BaseModel):
    is_total_full: bool
    is_free_full: bool


class BillingCredits:
    """İki istemci de chat'in servis token'ını taşıyan ServiceClient olmalıdır.

    cancelling ayrıdır. Rezerv uçları hata verip devreyi açınca iptaller de gönderilmezdi, oysa
    iptale en çok o anda ihtiyaç var.
    """

    def __init__(
        self, billing: ServiceClient, *, cancelling: ServiceClient, max_answer_seconds: int
    ) -> None:
        self._billing = billing
        self._cancelling = cancelling
        self._max_answer_seconds = max_answer_seconds
        # asyncio göreve zayıf referans tutar. Burada tutulmayan görev yarıda kaybolabilirdi.
        self._cancels: set[asyncio.Task[None]] = set()

    async def is_day_full(self, owner: Owner) -> bool:
        reason: int | str
        try:
            # Tekrar denenmez, kullanıcı cevabını bekliyor.
            response = await self._billing.get(TODAY_PATH, retry=False)
            if response.status_code == 200:
                today = _TodaysLimits.model_validate_json(response.content)
                return today.is_total_full or (isinstance(owner, Guest) and today.is_free_full)
            reason = response.status_code
        except (ServiceUnavailableError, ServiceTokenError, ValidationError) as error:
            reason = type(error).__name__
        logger.warning("billing.limits_unknown", extra={"reason": reason})
        return False

    async def reserve(
        self, owner: Owner, answer_id: uuid.UUID, estimated_cost: int
    ) -> uuid.UUID | None:
        if isinstance(owner, Guest):
            payer = {"workspace_id": None, "trial_session_id": str(owner.trial_session_id)}
        else:
            payer = {"workspace_id": str(owner.workspace_id), "trial_session_id": None}
        body = {
            **payer,
            "source": "chat",
            "ref_id": str(answer_id),
            "kind": None,
            "estimated_cost": estimated_cost,
            "max_duration_seconds": self._max_answer_seconds,
        }
        try:
            response = await self._billing.post(PATH, json=body)
        except ServiceTokenError as error:
            logger.error("billing.token_refused")
            raise ServiceUnavailableError(self._billing.service) from error
        if response.status_code != 200:
            raise self._refusal(response)
        reservation_id = response.json()["reservation_id"]
        return None if reservation_id is None else uuid.UUID(reservation_id)

    def _refusal(self, response: httpx2.Response) -> Exception:
        status = response.status_code
        problem: dict[str, Any] = response.json() if 400 <= status < 500 else {}
        code = problem.get("code")
        if status == 402:
            return InsufficientCreditError(problem["available_cost"])
        if status == 429 and code is not None:
            retry_after = response.headers.get("retry-after")
            return SpendingLimitedError(code, problem.get("available_cost") or 0, retry_after)
        if code == "workspace_closed":
            return WorkspaceClosedError()
        # Yetki ya da kod hatası. Kullanıcı bunu düzeltemez, ona 503 döner.
        logger.error("billing.reserve_refused", extra={"status": status, "code": code})
        return ServiceUnavailableError(self._billing.service)

    def cancel(self, answer_id: uuid.UUID) -> None:
        # Ayrı görev, çünkü istek kesildiğinde onun içindeki bir bekleme de kesilirdi.
        task = asyncio.create_task(self._cancel(answer_id))
        self._cancels.add(task)
        task.add_done_callback(self._cancels.discard)

    async def _cancel(self, answer_id: uuid.UUID) -> None:
        reason: int | str
        try:
            body = {"source": "chat", "ref_id": str(answer_id)}
            response = await self._cancelling.post(f"{PATH}/cancel", json=body)
            if response.status_code == 204:
                return
            reason = response.status_code
        except Exception as error:
            # Bu görevin hatasını kimse beklemiyor. Ayrılan kredi rezervin süresi dolunca döner.
            reason = type(error).__name__
        logger.warning(
            "billing.cancel_not_delivered",
            extra={"message_id": str(answer_id), "reason": reason},
        )

    async def aclose(self) -> None:
        """Süren iptalleri bekler."""
        if self._cancels:
            await asyncio.wait(self._cancels, timeout=CLOSE_SECONDS)
