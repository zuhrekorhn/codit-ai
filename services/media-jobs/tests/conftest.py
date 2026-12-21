"""media-jobs testlerinin ortak fixture'ları."""

import asyncio
import json
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

EVENTS = Path(__file__).resolve().parents[3] / "contracts" / "events"

# Olayın şemaya göre hataları. Boş liste: olay sözleşmeye uyuyor.
type SchemaErrors = Callable[[str, dict[str, Any]], list[str]]


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
def event_schema_errors() -> SchemaErrors:
    """media.* olayının gövdesini zarfıyla birlikte sözleşmedeki şemayla denetler."""

    def load(name: str) -> Any:
        return json.loads((EVENTS / name).read_text(encoding="utf-8"))

    names = ["envelope.schema.json", "media.completed.v1.json", "media.failed.v1.json"]
    registry = Registry().with_resources((n, Resource.from_contents(load(n))) for n in names)

    def errors(event_type: str, payload: dict[str, Any]) -> list[str]:
        event = {
            "event_id": str(uuid.uuid4()),
            "event_type": event_type,
            "event_version": 1,
            "occurred_at": "2026-12-21T10:00:00Z",
            "producer": "media-jobs",
            "trace_id": "0" * 31 + "1",
            "payload": payload,
        }
        validator = Draft202012Validator(load(f"{event_type}.v1.json"), registry=registry)
        return [error.message for error in validator.iter_errors(event)]

    return errors
