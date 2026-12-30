"""usage testlerinin ortak fixture'ları."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from codit_platform.consumer import Outcome, process_event
from codit_platform.db import create_engine
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import metadata, processed_events
from usage_service.config import UsageApiSettings
from usage_service.main import create_app
from usage_service.worker import HANDLERS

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


@pytest.fixture
def send(engine: AsyncEngine, make_event: Callable[..., bytes]) -> Callable[..., Any]:
    """Olayı worker'ın işlediği gibi işler."""

    async def send(example: str, occurred_at: str = "2026-12-10T09:00:00Z", **payload: Any) -> None:
        body = make_event(example, occurred_at=occurred_at, **payload)
        assert await process_event(engine, processed_events, body, {}, HANDLERS) is Outcome.ACK

    return send


def api_settings(database_url: str) -> UsageApiSettings:
    """Keycloak'ın adresi hiçbir yere gitmez."""
    return UsageApiSettings.model_validate(
        {
            "USAGE_DATABASE_URL": database_url,
            "KEYCLOAK_URL": "http://127.0.0.1:1",
            "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            "ACCOUNT_URL": "http://127.0.0.1:1",
            "CHAT_URL": "http://127.0.0.1:1",
            "MODEL_URL": "http://127.0.0.1:1",
            "BILLING_URL": "http://127.0.0.1:1",
            "USAGE_URL": "http://127.0.0.1:1",
            "MEDIA_JOBS_URL": "http://127.0.0.1:1",
            "LITELLM_URL": "http://127.0.0.1:1",
            "RABBITMQ_METRICS_URL": "http://127.0.0.1:1",
            "KEYCLOAK_HEALTH_URL": "http://127.0.0.1:1",
        }
    )


class _FakeVerifier:
    """İmzayı geçerli sayar ve token'da bu rollerin yazdığını söyler."""

    def __init__(self, roles: list[str]) -> None:
        self._claims = {
            "uid": str(uuid.uuid4()),
            "wids": [str(uuid.uuid4())],
            "roles": roles,
            "acr": "mfa",
        }

    async def verify(self, token: str) -> dict[str, Any]:
        return {"sub": "kc", **self._claims}


type SignIn = Callable[..., AbstractAsyncContextManager[AsyncClient]]


@pytest.fixture
def sign_in(engine: AsyncEngine) -> SignIn:
    """Bu rollerle giriş yapmış istemci. Uygulama gerçek, veritabanı bu testinki."""

    @asynccontextmanager
    async def sign_in(*roles: str) -> AsyncIterator[AsyncClient]:
        app = create_app(api_settings(engine.url.render_as_string(hide_password=False)))
        app.state.token_verifier = _FakeVerifier(list(roles))
        headers = {"Authorization": "Bearer t-1"}
        transport = ASGITransport(app)
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=transport, base_url="http://usage", headers=headers) as client,
        ):
            yield client

    return sign_in


@pytest.fixture
async def admin_client(sign_in: SignIn) -> AsyncIterator[AsyncClient]:
    async with sign_in("user", "admin") as client:
        yield client
