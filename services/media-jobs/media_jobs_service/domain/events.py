"""media.completed ve media.failed olaylarının gövdeleri (contracts/events/*.json).

Gövdede istek metni yoktur. Yalnızca kimlikler, sabit seçenekler ve tutarlar vardır.
"""

import uuid
from typing import Any

from media_jobs_service.domain.amounts import Amounts
from media_jobs_service.domain.job import ErrorCode, Job


def _common(job: Job, amounts: Amounts) -> dict[str, Any]:
    price = job.price
    return _key_costs(job, amounts) | {
        "job_id": str(job.id),
        "message_id": str(job.message_id),
        "conversation_id": str(job.conversation_id),
        "workspace_id": str(job.workspace_id),
        "user_id": str(job.user_id),
        "reservation_id": str(job.reservation_id) if job.reservation_id else None,
        "model_id": str(job.model_id),
        "kind": job.kind,
        "options": dict(job.options),
        "pricing": price.pricing,
        "input_tokens": amounts.input_tokens,
        "output_tokens": amounts.output_tokens,
        "input_per_mtok": price.input_per_mtok,
        "output_per_mtok": price.output_per_mtok,
        "unit": price.unit,
        "unit_count": amounts.unit_count,
        "unit_price": price.unit_price,
        "cost": amounts.cost,
        "platform_cost": amounts.platform_cost,
        "cost_notes": list(amounts.cost_notes),
    }


def _key_costs(job: Job, amounts: Amounts) -> dict[str, Any]:
    """Tutarın anahtara yazılan hali. Anahtar bilinmiyorsa ya da tutar 0 ise alan yoktur."""
    total = amounts.cost + amounts.platform_cost
    if job.key_id is None or total == 0:
        return {}
    return {"key_costs": [{"key_id": str(job.key_id), "cost": total}]}


def completed_payload(
    job: Job, amounts: Amounts, file_ids: list[uuid.UUID], latency_ms: int
) -> dict[str, Any]:
    if job.reservation_id is None:
        raise ValueError("Tamamlanan işin rezervi olmalı")
    return _common(job, amounts) | {
        "usage_estimated": amounts.usage_estimated,
        "file_ids": [str(file_id) for file_id in file_ids],
        "latency_ms": latency_ms,
    }


def failed_payload(
    job: Job, error_code: ErrorCode, amounts: Amounts, latency_ms: int | None
) -> dict[str, Any]:
    return _common(job, amounts) | {"error_code": error_code, "latency_ms": latency_ms}
