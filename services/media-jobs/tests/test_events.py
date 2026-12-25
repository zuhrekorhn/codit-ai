"""Olay gövdeleri sözleşmedeki şemalara uyar (contracts/events/media.*.v1.json)."""

import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from media_jobs_service.domain.amounts import NO_USAGE, Outcome, Usage, amounts
from media_jobs_service.domain.events import completed_payload, failed_payload
from media_jobs_service.domain.job import ErrorCode, Job, PriceCopy

EVENTS = Path(__file__).resolve().parents[3] / "contracts" / "events"
SCHEMAS = ["envelope.schema.json", "media.completed.v1.json", "media.failed.v1.json"]
REGISTRY = Registry().with_resources(
    (name, Resource.from_contents(json.loads((EVENTS / name).read_text(encoding="utf-8"))))
    for name in SCHEMAS
)
TOKEN = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 200, 11_193_000, 3_268_000)
UNIT = PriceCopy("unit", None, None, "image", 4_000_000, None, None, 4_000_000, 4_000_000)
ERROR_CODES: list[ErrorCode] = [
    "provider_error",
    "timeout",
    "rejected",
    "interrupted",
    "not_started",
    "save_failed",
]


def _errors(event_type: str, payload: dict[str, Any]) -> list[str]:
    schema = json.loads((EVENTS / f"{event_type}.v1.json").read_text(encoding="utf-8"))
    event = {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "event_version": 1,
        "occurred_at": "2026-12-21T10:00:00Z",
        "producer": "media-jobs",
        "trace_id": "07abe4f13345a96c6f8abeb9cac064c8",
        "payload": payload,
    }
    validator = Draft202012Validator(
        schema, registry=REGISTRY, format_checker=Draft202012Validator.FORMAT_CHECKER
    )
    return [error.message for error in validator.iter_errors(event)]


def _required(event_type: str) -> set[str]:
    schema = json.loads((EVENTS / f"{event_type}.v1.json").read_text(encoding="utf-8"))
    return set(schema["properties"]["payload"]["required"])


def _job(price: PriceCopy, reservation_id: uuid.UUID | None = None) -> Job:
    return Job(
        id=uuid.uuid4(),
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        model_id=uuid.uuid4(),
        requested_model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "low"},
        gateway_model_name="gorsel-model",
        size="1024x1024",
        width=1024,
        height=1024,
        prompt_bytes=40,
        status="running",
        error_code=None,
        reservation_id=reservation_id or uuid.uuid4(),
        max_duration_seconds=300,
        price=price,
        file_id=uuid.uuid4(),
        input_tokens=None,
        output_tokens=None,
        cost=None,
        platform_cost=None,
        cost_notes=(),
        usage_estimated=False,
        created_at=datetime.now(UTC),
        started_at=datetime.now(UTC),
        finished_at=None,
    )


@pytest.mark.parametrize("price", [TOKEN, UNIT], ids=["token", "birim"])
@pytest.mark.parametrize(
    "usage", [Usage(34, 1449), Usage(None, 1449), NO_USAGE], ids=["tam", "kısmi", "yok"]
)
def test_tamamlanan_isin_govdesi_semaya_uyar(price: PriceCopy, usage: Usage) -> None:
    job = _job(price)
    file_id = uuid.uuid4()
    payload = completed_payload(job, amounts("completed", price, usage), [file_id], 9200)
    assert _errors("media.completed", payload) == []
    assert set(payload) == _required("media.completed")
    assert payload["file_ids"] == [str(file_id)]


@pytest.mark.parametrize("price", [TOKEN, UNIT], ids=["token", "birim"])
@pytest.mark.parametrize(
    "usage", [Usage(34, 1449), Usage(None, 1449), NO_USAGE], ids=["tam", "kısmi", "yok"]
)
@pytest.mark.parametrize("error_code", ERROR_CODES)
def test_hatanin_govdesi_semaya_uyar(price: PriceCopy, usage: Usage, error_code: ErrorCode) -> None:
    job = _job(price)
    outcome: Outcome = error_code
    latency = None if error_code == "not_started" else 4100
    payload = failed_payload(job, error_code, amounts(outcome, price, usage), latency)
    assert _errors("media.failed", payload) == []
    assert set(payload) == _required("media.failed")


def test_rezervi_alinamayan_isin_govdesinde_rezerv_bos() -> None:
    job = replace(_job(TOKEN), reservation_id=None)
    payload = failed_payload(job, "not_started", amounts("not_started", TOKEN), None)
    assert payload["reservation_id"] is None
    assert _errors("media.failed", payload) == []


def test_rezervsiz_is_tamamlanamaz() -> None:
    job = replace(_job(TOKEN), reservation_id=None)
    with pytest.raises(ValueError, match="rezervi"):
        completed_payload(job, amounts("completed", TOKEN), [uuid.uuid4()], 100)


def test_govde_fiyatin_kopyasini_tasir() -> None:
    payload = failed_payload(_job(TOKEN), "timeout", amounts("timeout", TOKEN), 180_000)
    assert payload["input_per_mtok"] == TOKEN.input_per_mtok
    assert payload["output_per_mtok"] == TOKEN.output_per_mtok
    assert payload["platform_cost"] == TOKEN.typical_cost
    assert payload["cost_notes"] == ["cost_unknown"]


def test_tutar_istegin_gittigi_anahtara_yazilir() -> None:
    job = replace(_job(TOKEN), key_id=uuid.uuid4())

    done = completed_payload(job, amounts("completed", TOKEN, Usage(34, 1449)), [uuid.uuid4()], 9)
    late = failed_payload(job, "timeout", amounts("timeout", TOKEN), 180_000)

    assert done["key_costs"] == [{"key_id": str(job.key_id), "cost": done["cost"]}]
    assert late["key_costs"] == [{"key_id": str(job.key_id), "cost": late["platform_cost"]}]
    assert _errors("media.completed", done) == _errors("media.failed", late) == []


def test_anahtar_bilinmiyorsa_ya_da_tutar_yoksa_alan_yoktur() -> None:
    known = replace(_job(TOKEN), key_id=uuid.uuid4())

    unknown = failed_payload(_job(TOKEN), "timeout", amounts("timeout", TOKEN), 1)
    free = failed_payload(known, "provider_error", amounts("provider_error", TOKEN), 1)

    assert "key_costs" not in unknown
    assert "key_costs" not in free
