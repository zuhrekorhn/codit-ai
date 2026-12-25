"""Yöneticinin "Dene" isteğini ve soru setinin sorularını kullanım kaydına çevirir.

Sözleşme: contracts/events/model.tried.v1.json.
"""

import uuid
from typing import Annotated

from codit_platform.consumer import Event
from pydantic import Field

from usage_service.adapters.key_costs import KeyCostFields
from usage_service.adapters.payload import parse_payload
from usage_service.domain.usage_record import ADMIN_WORKSPACE_ID, FinishReason, Purpose, UsageRecord

# strict: 12.0 ya da "12" sayı sayılmaz. Tutarlar sözleşmede tam sayıdır.
Amount = Annotated[int, Field(ge=0, strict=True)]


class _Tried(KeyCostFields):
    try_id: uuid.UUID
    model_id: uuid.UUID
    # Alan sonradan eklendi, eski olayda yoktur.
    purpose: Purpose = "try"
    run_name: str | None = None
    error_code: str | None
    finish_reason: FinishReason | None
    cost: Amount
    cost_notes: tuple[str, ...]
    usage_estimated: bool
    latency_ms: Amount | None
    input_tokens: Amount | None
    output_tokens: Amount | None
    input_per_mtok: Amount | None
    output_per_mtok: Amount | None
    cached_input_tokens: Amount | None
    cache_write_tokens: Amount | None
    cache_read_per_mtok: Amount | None
    cache_write_per_mtok: Amount | None
    reasoning_effort: str | None
    reasoning_tokens: Amount | None


def to_usage_record(event: Event) -> UsageRecord:
    tried = parse_payload(_Tried, event)
    return UsageRecord(
        source="admin",
        ref_id=tried.try_id,
        workspace_id=ADMIN_WORKSPACE_ID,
        user_id=None,
        trial_session_id=None,
        status="completed" if tried.error_code is None else "failed",
        occurred_at=event.occurred_at,
        # Denemenin parasını kimse ödemez, tamamı platform gideridir.
        platform_cost=tried.cost,
        estimated_cost=tried.cost if tried.usage_estimated else 0,
        # Denemede modeli kurallar seçmez ve yedeğe geçilmez.
        selection_mode=None,
        requested_model_id=None,
        task_type=None,
        classifier_version=None,
        fallback_from_model_id=None,
        key_costs=tried.split(),
        # Kalan alanlar olayda ve kayıtta aynı adı taşır.
        **tried.model_dump(exclude={"try_id", "key_costs"}),
    )
