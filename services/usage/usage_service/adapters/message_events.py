"""chat'in mesaj olaylarını kullanım kaydına çevirir.

Sözleşme: contracts/events/message.completed.v1.json ve message.failed.v1.json.
Tanınmayan alanlar yok sayılır, şemalar dinleyen tarafta esnektir.
"""

import uuid
from typing import Annotated

from codit_platform.consumer import Event
from pydantic import BaseModel, Field

from usage_service.adapters.payload import parse_payload
from usage_service.domain.usage_record import FinishReason, SelectionMode, UsageRecord

# strict: 12.0 ya da "12" sayı sayılmaz. Tutarlar sözleşmede tam sayıdır.
Amount = Annotated[int, Field(ge=0, strict=True)]


class _Message(BaseModel):
    message_id: uuid.UUID
    workspace_id: uuid.UUID | None
    user_id: uuid.UUID | None
    trial_session_id: uuid.UUID | None
    cost: Amount
    selection_mode: SelectionMode
    requested_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str
    # Bu iki alan sonradan eklendi. Onlardan önce yazılmış olaylar kuyrukta bekliyor olabilir.
    system_prompt_version: str | None = None
    reasoning_effort: str | None = None
    fallback_from_model_id: uuid.UUID | None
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


def to_usage_record(event: Event) -> UsageRecord:
    failed = event.event_type == "message.failed"
    message = parse_payload(_Failed if failed else _Completed, event)
    return UsageRecord(
        source="chat",
        ref_id=message.message_id,
        status="failed" if failed else "completed",
        occurred_at=event.occurred_at,
        # Kalan alanlar olayda ve kayıtta aynı adı taşır.
        **message.model_dump(exclude={"message_id"}),
    )
