"""media-jobs'un görsel ve video olaylarını işler.

Sözleşme: contracts/events/media.completed.v1.json ve media.failed.v1.json.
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
from billing_service.domain.reservation import MediaKind

logger = logging.getLogger(__name__)

# strict: 12.0 ya da "12" sayı sayılmaz. Tutarlar sözleşmede tam sayıdır.
Amount = Annotated[int, Field(ge=0, strict=True)]


class _Job(BaseModel):
    """Yalnızca gereken alanlar."""

    job_id: uuid.UUID
    workspace_id: uuid.UUID
    # Boşsa billing rezerv isteğine hiç cevap vermemiştir (not_started).
    reservation_id: uuid.UUID | None
    kind: MediaKind
    cost: Amount
    platform_cost: Amount
    cost_notes: tuple[str, ...]


async def settle_media(session: AsyncSession, event: Event) -> None:
    job = parse_payload(_Job, event)
    result = JobResult(
        source="media",
        ref_id=job.job_id,
        workspace_id=job.workspace_id,
        trial_session_id=None,
        is_completed=event.event_type == "media.completed",
        cost=job.cost,
        platform_cost=job.platform_cost,
        cost_unknown="cost_unknown" in job.cost_notes,
        occurred_at=event.occurred_at,
        kind=job.kind,
    )
    settle = SettleJob(SqlSettlements(session))
    if job.reservation_id is None:
        await settle.close_unstarted(result)
    elif not await settle(result):
        # Rezervi açılmış işin kaydı yoksa harcama hiçbir yere yazılmamış demektir. İz
        # bırakılmaz, yoksa kayıp görünmez olurdu.
        logger.warning("billing.unknown_job", extra={"event_id": str(event.event_id)})
