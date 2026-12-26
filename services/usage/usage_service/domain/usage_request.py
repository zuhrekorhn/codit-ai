"""İstek kayıtları listesinin satırı, süzgeçleri ve sayfası (contracts/openapi/usage.yaml)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from usage_service.domain.date_range import DateRange
from usage_service.domain.usage_record import FinishReason, SelectionMode, Source, Status

Origin = Literal["member", "trial", "deleted", "admin", "eval", "route", "summary", "script"]


@dataclass(frozen=True)
class ListPosition:
    """Kaydın listedeki yeri. Aynı anda biten kayıtları kimlik ayırır."""

    occurred_at: datetime
    id: uuid.UUID


@dataclass(frozen=True, kw_only=True)
class UsageRequest:
    """Bir kullanım kaydının yöneticiye gösterilen alanları. Kullanıcı, çalışma alanı ve mesaj
    kimliği bilerek yoktur. Tutarlar USD mikro-cent."""

    id: uuid.UUID
    occurred_at: datetime
    source: Source
    origin: Origin
    status: Status
    error_code: str | None
    finish_reason: FinishReason | None
    model_id: uuid.UUID | None
    requested_model_id: uuid.UUID | None
    fallback_from_model_id: uuid.UUID | None
    fallback_from_cost: int
    selection_mode: SelectionMode | None
    reasoning_effort: str | None
    latency_ms: int | None
    input_tokens: int | None
    cached_input_tokens: int | None
    cache_write_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    usage_estimated: bool
    cost: int
    platform_cost: int
    estimated_cost: int
    web_search_calls: int
    web_search_cost: int
    cost_notes: Sequence[str]

    @property
    def position(self) -> ListPosition:
        return ListPosition(self.occurred_at, self.id)


@dataclass(frozen=True, kw_only=True)
class RequestFilter:
    """None olan süzgeç uygulanmaz, diğerlerinin hepsi birden uygulanır."""

    days: DateRange
    model_id: uuid.UUID | None = None
    without_models: Sequence[uuid.UUID] = ()
    status: Status | None = None
    origins: Sequence[Origin] | None = None
    run_name: str | None = None
    cost_note: str | None = None


@dataclass(frozen=True)
class RequestPage:
    items: Sequence[UsageRequest]
    # Sonraki sayfa bu kaydın ardından başlar. None: liste bitti.
    next_after: ListPosition | None
