"""chat'in mesaj olaylarını kullanım kaydına çevirir.

Sözleşme: contracts/events/message.completed.v1.json ve message.failed.v1.json.
Tanınmayan alanlar yok sayılır, şemalar dinleyen tarafta esnektir.
"""

import logging
import uuid
from typing import Annotated, Literal

from codit_platform.consumer import Event
from pydantic import Field

from usage_service.adapters.key_costs import KeyCostFields
from usage_service.adapters.payload import parse_payload
from usage_service.domain.cost import missing_notes, split_cost
from usage_service.domain.usage_record import FinishReason, SelectionMode, UsageRecord

logger = logging.getLogger(__name__)

# strict: 12.0 ya da "12" sayı sayılmaz. Tutarlar sözleşmede tam sayıdır.
Amount = Annotated[int, Field(ge=0, strict=True)]


class _Message(KeyCostFields):
    message_id: uuid.UUID
    workspace_id: uuid.UUID | None
    user_id: uuid.UUID | None
    trial_session_id: uuid.UUID | None
    cost: Amount
    selection_mode: SelectionMode
    requested_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str
    # Sonradan eklenen alanlar. Onlardan önce yazılmış olaylar kuyrukta bekliyor olabilir.
    platform_cost: Amount = 0
    # Tanınmayan not kaydı düşürmez. None, olayın bu alanı hiç taşımadığını söyler.
    cost_notes: tuple[str, ...] | None = None
    system_prompt_version: str | None = None
    reasoning_effort: str | None = None
    web_search_calls: Amount = 0
    web_search_cost: Amount = 0
    web_search_per_call: Amount | None = None
    fallback_from_model_id: uuid.UUID | None
    # Bu alan da sonradan eklendi.
    fallback_from_cost: Amount = 0
    usage_estimated: bool


class _Completed(_Message):
    model_id: uuid.UUID
    input_tokens: Amount
    output_tokens: Amount
    input_per_mtok: Amount
    output_per_mtok: Amount
    latency_ms: Amount
    finish_reason: FinishReason
    cached_input_tokens: Amount
    cache_write_tokens: Amount
    cache_read_per_mtok: Amount | None
    cache_write_per_mtok: Amount | None
    # Bu alan da sonradan eklendi.
    reasoning_tokens: Amount | None = None


class _Failed(_Message):
    model_id: uuid.UUID | None
    error_code: str
    input_tokens: Amount | None
    output_tokens: Amount | None
    input_per_mtok: Amount | None
    output_per_mtok: Amount | None
    # Bu alan da sonradan eklendi.
    latency_ms: Amount | None = None


def to_usage_record(event: Event) -> UsageRecord:
    message: _Failed | _Completed
    status: Literal["completed", "failed"]
    if event.event_type == "message.failed":
        message, status = parse_payload(_Failed, event), "failed"
    else:
        message, status = parse_payload(_Completed, event), "completed"
    cost = split_cost(
        message.cost,
        message.platform_cost,
        status=status,
        is_trial=message.trial_session_id is not None,
        usage_estimated=message.usage_estimated,
    )
    notes = message.cost_notes
    return UsageRecord(
        source="chat",
        ref_id=message.message_id,
        status=status,
        occurred_at=event.occurred_at,
        cost=cost.total,
        platform_cost=cost.platform,
        estimated_cost=cost.estimated,
        cost_notes=_missing_notes(message, status) if notes is None else notes,
        key_costs=message.split(),
        fallback_from_cost=_fallback_cost(message),
        # Kalan alanlar olayda ve kayıtta aynı adı taşır.
        **message.model_dump(
            exclude={
                "message_id",
                "cost",
                "platform_cost",
                "cost_notes",
                "key_costs",
                "fallback_from_cost",
            }
        ),
    )


def _fallback_cost(message: _Message) -> int:
    """Tutarsız değer yalnızca tutarın hangi modele yazıldığını bozar, kaydı düşürmez."""
    cost = message.fallback_from_cost
    if cost > message.platform_cost or (cost and message.fallback_from_model_id is None):
        logger.error("usage.wrong_fallback_cost", extra={"ref_id": str(message.message_id)})
        return 0
    return cost


def _missing_notes(
    message: _Failed | _Completed, status: Literal["completed", "failed"]
) -> tuple[str, ...]:
    return missing_notes(
        status=status,
        finish_reason=message.finish_reason if isinstance(message, _Completed) else None,
        input_tokens=message.input_tokens,
        output_tokens=message.output_tokens,
        usage_estimated=message.usage_estimated,
        reasoning_effort=message.reasoning_effort,
        has_fallback=message.fallback_from_model_id is not None,
    )
