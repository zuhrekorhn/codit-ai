"""usage testlerinin ortak fixture'ları."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from codit_platform.db import create_engine
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import metadata

EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "events" / "examples"


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Tabloları açılmış, bu teste ait gerçek bir veritabanı."""
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def make_event() -> Callable[..., bytes]:
    """Sözleşmedeki bir örnek olayın kopyasını üretir. Her kopya yeni bir olay ve mesaj (ya da
    deneme) olur.

    occurred_at zarfa, diğer değişiklikler içeriğe yazılır.
    """

    def make(example: str, *, occurred_at: str | None = None, **payload: Any) -> bytes:
        event = json.loads((EXAMPLES / f"{example}.json").read_text(encoding="utf-8"))
        event["event_id"] = str(uuid.uuid4())
        if occurred_at is not None:
            event["occurred_at"] = occurred_at
        ref = "try_id" if event["event_type"] == "model.tried" else "message_id"
        event["payload"] |= {ref: str(uuid.uuid4()), **payload}
        return json.dumps(event).encode()

    return make
