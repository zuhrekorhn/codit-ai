"""media-jobs'un görsel ve video olaylarını kullanım kaydına çevirir.

Sözleşme: contracts/events/media.completed.v1.json ve media.failed.v1.json.
Tanınmayan alanlar yok sayılır, şemalar dinleyen tarafta esnektir.
"""

import logging
import uuid
from typing import Annotated, Literal

from codit_platform.consumer import Event
from pydantic import Field

from usage_service.adapters.key_costs import KeyCostFields
from usage_service.adapters.payload import parse_payload
from usage_service.domain.cost import split_cost
from usage_service.domain.usage_record import Unit, UsageRecord

logger = logging.getLogger(__name__)

# strict: 12.0 ya da "12" sayı sayılmaz. Tutarlar sözleşmede tam sayıdır.
Amount = Annotated[int, Field(ge=0, strict=True)]


class _Job(KeyCostFields):
    job_id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    model_id: uuid.UUID
    cost: Amount
    platform_cost: Amount
    cost_notes: tuple[str, ...]
    input_tokens: Amount | None
    output_tokens: Amount | None
    input_per_mtok: Amount | None
    output_per_mtok: Amount | None
    unit: Unit | None
    unit_count: Amount | None
    unit_price: Amount | None
    latency_ms: Amount | None
    error_code: str | None = None
    # media.failed'de yoktur, hata kaydının tutarı zaten tahmin sayılmaz.
    usage_estimated: bool = False


def to_usage_record(event: Event) -> UsageRecord:
    job = parse_payload(_Job, event)
    status: Literal["completed", "failed"] = (
        "failed" if event.event_type == "media.failed" else "completed"
    )
    cost = split_cost(
        job.cost,
        job.platform_cost,
        status=status,
        is_trial=False,
        usage_estimated=job.usage_estimated,
    )
    tokens = (job.input_tokens, job.output_tokens, job.input_per_mtok, job.output_per_mtok)
    keep_tokens = _is_whole("tokens", tokens, event)
    keep_units = _is_whole("units", (job.unit, job.unit_count, job.unit_price), event)
    return UsageRecord(
        source="media",
        ref_id=job.job_id,
        workspace_id=job.workspace_id,
        user_id=job.user_id,
        trial_session_id=None,
        model_id=job.model_id,
        status=status,
        error_code=job.error_code,
        cost=cost.total,
        platform_cost=cost.platform,
        estimated_cost=cost.estimated,
        cost_notes=job.cost_notes,
        key_costs=job.split(),
        latency_ms=job.latency_ms,
        # Görselde modeli kurallar seçmez, yedeğe de geçilmez.
        selection_mode=None,
        requested_model_id=None,
        task_type=None,
        classifier_version=None,
        fallback_from_model_id=None,
        usage_estimated=job.usage_estimated,
        occurred_at=event.occurred_at,
        input_tokens=job.input_tokens if keep_tokens else None,
        output_tokens=job.output_tokens if keep_tokens else None,
        input_per_mtok=job.input_per_mtok if keep_tokens else None,
        output_per_mtok=job.output_per_mtok if keep_tokens else None,
        unit=job.unit if keep_units else None,
        unit_count=job.unit_count if keep_units else None,
        unit_price=job.unit_price if keep_units else None,
    )


def _is_whole(group: str, values: tuple[object, ...], event: Event) -> bool:
    """Kayıt bir grubu ya bütün alanlarıyla ya hiç taşımaz (tbl_usage_records, quantity CHECK).

    Hata olayında fiyat dolu, sayı boş gelebilir. Fiyatın tek başına anlamı yok, o zaman grubun
    hepsi boş yazılır. Bunu log'a yazarım: sözleşme kayarsa fiyatlar sessizce kaybolmasın.
    """
    filled = sum(value is not None for value in values)
    if 0 < filled < len(values):
        logger.info(
            "usage.partial_quantity", extra={"event_id": str(event.event_id), "group": group}
        )
        return False
    return True
