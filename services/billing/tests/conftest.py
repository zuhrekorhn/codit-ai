"""billing testlerinin ortak fixture'ları."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import pytest
from codit_platform.db import create_engine
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.tables import (
    credit_rate,
    metadata,
    spending_limits,
    welcome_settings,
)
from billing_service.config import BillingApiSettings
from billing_service.main import create_app

ADMIN = uuid.UUID("018f0000-0000-7000-8000-000000000001")
# Giriş yapan üyenin çalışma alanı.
WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")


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
        # Çoğu test sınıra takılmamalı. Freni deneyen testler kendi sınırını koyar.
        high = dict.fromkeys(
            ("total_limit_cost", "free_limit_cost", "free_workspace_limit_cost"), 100_000_000_000
        )
        await connection.execute(insert(spending_limits).values(high | {"max_open_answers": 20}))
        # Migration'ın yazdığı başlangıç ayarı.
        await connection.execute(insert(credit_rate).values(credits_per_usd=1000))
        await connection.execute(
            insert(welcome_settings).values(is_enabled=True, amount_millicredits=500_000)
        )
    yield engine
    await engine.dispose()


class _FakeVerifier:
    """İmzayı geçerli sayar ve token'da bu bilgilerin yazdığını söyler."""

    def __init__(self, roles: list[str], service: str | None) -> None:
        user = {"uid": str(ADMIN), "wids": [str(WORKSPACE)], "roles": roles, "acr": "mfa"}
        self._claims: dict[str, Any] = user if service is None else {"azp": service}

    async def verify(self, token: str) -> dict[str, Any]:
        return {"sub": "kc", **self._claims}


type SignIn = Callable[..., AbstractAsyncContextManager[AsyncClient]]


@pytest.fixture
def sign_in(engine: AsyncEngine) -> SignIn:
    """Bu rollerle giriş yapmış kullanıcı ya da adı verilen servis.

    Uygulama gerçek, veritabanı bu testinki.
    """

    @asynccontextmanager
    async def sign_in(*roles: str, service: str | None = None) -> AsyncIterator[AsyncClient]:
        app = create_app(
            BillingApiSettings.model_validate(
                {
                    "BILLING_DATABASE_URL": engine.url.render_as_string(hide_password=False),
                    "KEYCLOAK_URL": "http://127.0.0.1:1",
                    "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
                }
            )
        )
        app.state.token_verifier = _FakeVerifier(list(roles), service)
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app),
                base_url="http://billing",
                headers={"Authorization": "Bearer t-1"},
            ) as client,
        ):
            yield client

    return sign_in


@pytest.fixture
async def member(sign_in: SignIn) -> AsyncIterator[AsyncClient]:
    async with sign_in("user") as client:
        yield client


@pytest.fixture
async def admin(sign_in: SignIn) -> AsyncIterator[AsyncClient]:
    async with sign_in("user", "admin") as client:
        yield client


@pytest.fixture
async def chat(sign_in: SignIn) -> AsyncIterator[AsyncClient]:
    async with sign_in(service="chat") as client:
        yield client
