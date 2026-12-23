"""model'in kendi istekleri: yönlendirme ve sohbet özetinin tutarını günün toplamına ekler.

Sözleşme: contracts/events/model.tried.v1.json.
"""

import uuid
from typing import Annotated, Literal

from codit_platform.consumer import Event
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from billing_service.adapters.payload import parse_payload
from billing_service.adapters.settlements import SqlSettlements
from billing_service.application.settle_job import SettleJob
from billing_service.domain.job_result import SiteCost


class _Tried(BaseModel):
    """Yalnızca gereken alanlar."""

    try_id: uuid.UUID
    # Alan sonradan eklendi, eski olayda yoktur.
    purpose: Literal["try", "eval", "route", "summary", "script"] = "try"
    # strict: 12.0 ya da "12" sayı sayılmaz. Tutarlar sözleşmede tam sayıdır.
    cost: Annotated[int, Field(ge=0, strict=True)]


async def count_model_request(session: AsyncSession, event: Event) -> None:
    tried = parse_payload(_Tried, event)
    # Yöneticinin denemesi, soru seti ve ölçüm betiği kullanıcıların sınırına sayılmaz, onların
    # sınırı ayrıdır.
    if tried.purpose in ("try", "eval", "script"):
        return
    await SettleJob(SqlSettlements(session)).count_site_cost(
        SiteCost(tried.try_id, tried.cost, event.occurred_at)
    )
