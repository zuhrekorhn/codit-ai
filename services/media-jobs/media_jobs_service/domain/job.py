"""Görsel işi: durumları, hata kodları ve işin açılırken kopyalanan fiyatı."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Status = Literal["reserving", "reserved", "running", "completed", "failed"]
ErrorCode = Literal[
    "provider_error", "timeout", "rejected", "interrupted", "not_started", "save_failed"
]
Pricing = Literal["token", "unit"]

# Genel sınırda sayılan, yani henüz bitmemiş işler.
OPEN_STATUSES: tuple[Status, ...] = ("reserving", "reserved", "running")
CLOSED_STATUSES: tuple[Status, ...] = ("completed", "failed")

# Rezerve bildirilen süre sınırı (contracts/openapi/media-jobs.yaml).
MAX_DURATION_SECONDS = 300


@dataclass(frozen=True)
class PriceCopy:
    """İş açılırken model'den kopyalanan fiyat ve tutarlar. Katalog sonradan değişse de iş
    kendi kopyasıyla hesaplanır."""

    pricing: Pricing
    input_per_mtok: int | None
    output_per_mtok: int | None
    unit: str | None
    unit_price: int | None
    expected_output_tokens: int | None
    typical_input_tokens: int | None
    estimated_cost: int
    typical_cost: int


@dataclass(frozen=True)
class Job:
    """tbl_media_jobs'un bir satırı. İstek metni hiçbir alanda yoktur."""

    id: uuid.UUID
    message_id: uuid.UUID
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    model_id: uuid.UUID
    requested_model_id: uuid.UUID | None
    kind: Literal["image"]
    options: dict[str, str]
    gateway_model_name: str
    size: str
    width: int
    height: int
    prompt_bytes: int
    status: Status
    error_code: ErrorCode | None
    reservation_id: uuid.UUID | None
    max_duration_seconds: int
    price: PriceCopy
    file_id: uuid.UUID | None
    input_tokens: int | None
    output_tokens: int | None
    cost: int | None
    platform_cost: int | None
    cost_notes: tuple[str, ...]
    usage_estimated: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES
