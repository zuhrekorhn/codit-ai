"""chat'in mesaj olaylarını işler.

Sözleşme: contracts/events/message.completed.v1.json ve message.failed.v1.json.
"""

import logging
import uuid
from typing import Annotated

from codit_platform.consumer import Event
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from billing_service.adapters.payload import parse_payload
from billing_service.adapters.settlements import SqlSettlements
from billing_service.application.settle_job import SettleJob
from billing_service.domain.job_result import JobResult

logger = logging.getLogger(__name__)

# strict: 12.0 ya da "12" sayı sayılmaz. Tutarlar sözleşmede tam sayıdır.
Amount = Annotated[int, Field(ge=0, strict=True)]


class _Message(BaseModel):
    """Yalnızca gereken alanlar. Geri kalanı okunsaydı alanı eksik eski olay işlenemezdi."""

    message_id: uuid.UUID
    workspace_id: uuid.UUID | None
    trial_session_id: uuid.UUID | None
    reservation_id: uuid.UUID | None
    cost: Amount
    platform_cost: Amount = 0
    cost_notes: tuple[str, ...] = ()


async def settle_message(session: AsyncSession, event: Event) -> None:
    message = parse_payload(_Message, event)
    result = JobResult(
        source="chat",
        ref_id=message.message_id,
        workspace_id=message.workspace_id,
        trial_session_id=message.trial_session_id,
        is_completed=event.event_type == "message.completed",
        cost=message.cost,
        platform_cost=message.platform_cost,
        cost_unknown="cost_unknown" in message.cost_notes,
        occurred_at=event.occurred_at,
    )
    if not await SettleJob(SqlSettlements(session))(result):
        # Kredi sisteminden önceki mesajın rezervi yoktur, kaydı da olmaz. Rezervi olan mesajın
        # kaydı bulunamadıysa harcama hiçbir yere yazılmamış demektir.
        level = logging.INFO if message.reservation_id is None else logging.WARNING
        logger.log(level, "billing.unknown_job", extra={"event_id": str(event.event_id)})
