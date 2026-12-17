"""Biten tek bir isteğin kullanım kaydı (services/usage/SCHEMA.md, tbl_usage_records)."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

Source = Literal["chat", "media"]
Status = Literal["completed", "failed"]
SelectionMode = Literal["auto", "manual", "trial"]
FinishReason = Literal["stop", "length", "cancelled", "content_filter"]

# Günlük özetin günü bu saate göre değişir.
USAGE_TIMEZONE = ZoneInfo("Europe/Istanbul")


@dataclass(frozen=True, kw_only=True)
class UsageRecord:
    """Sayılar ve fiyatlar olaydan olduğu gibi gelir, usage hesap yapmaz.

    Tutarlar USD mikro-cent. Token sayısı ve fiyatı None olan kayıt, sağlayıcıya hiç
    ulaşmamış bir hatadır. Ücretsiz denemede workspace_id ve user_id None olur.
    """

    source: Source
    ref_id: uuid.UUID
    workspace_id: uuid.UUID | None
    user_id: uuid.UUID | None
    trial_session_id: uuid.UUID | None
    model_id: uuid.UUID | None
    status: Status
    error_code: str | None = None
    input_tokens: int | None
    output_tokens: int | None
    input_per_mtok: int | None
    output_per_mtok: int | None
    cost: int
    latency_ms: int | None = None
    cached_input_tokens: int | None = None
    cache_write_tokens: int | None = None
    cache_read_per_mtok: int | None = None
    cache_write_per_mtok: int | None = None
    selection_mode: SelectionMode | None
    requested_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str | None
    system_prompt_version: str | None = None
    reasoning_effort: str | None = None
    # output_tokens'ın içindedir. None ise bilinmiyor, 0 ise model düşünmedi.
    reasoning_tokens: int | None = None
    fallback_from_model_id: uuid.UUID | None
    finish_reason: FinishReason | None = None
    usage_estimated: bool
    occurred_at: datetime

    @property
    def usage_date(self) -> date:
        return self.occurred_at.astimezone(USAGE_TIMEZONE).date()

    @property
    def lost_cost(self) -> int:
        """Platformun kaybı: sağlayıcı ücret aldı ama kullanıcıdan alınmadı."""
        return self.cost if self.status == "failed" else 0
