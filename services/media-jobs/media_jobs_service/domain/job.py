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
    # İsteğin gittiği sağlayıcı anahtarının model'deki kimliği. Bilinmiyorsa None.
    key_id: uuid.UUID | None = None

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES


@dataclass(frozen=True)
class JobRequest:
    """createJob'un gövdesi (media-jobs.yaml, JobRequest). Metin yoktur, yalnızca bayt sayısı."""

    message_id: uuid.UUID
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    # Boşsa varsayılan görsel modeli istendi.
    model_id: uuid.UUID | None
    kind: Literal["image"]
    options: dict[str, str]
    prompt_bytes: int

    def matches(self, job: Job) -> bool:
        """İş bu istekle mi açıldı? Gövdedeki bütün alanlar aynı olmalı. Boş model_id ile
        açık bir model kimliği aynı sayılmaz (media-jobs.yaml, createJob)."""
        return (
            self.message_id == job.message_id
            and self.conversation_id == job.conversation_id
            and self.workspace_id == job.workspace_id
            and self.user_id == job.user_id
            and self.model_id == job.requested_model_id
            and self.kind == job.kind
            and dict(self.options) == dict(job.options)
            and self.prompt_bytes == job.prompt_bytes
        )
