"""model testlerinin ortak fixture'ları."""

import asyncio
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine

from model_service.adapters.tables import metadata
from model_service.config import ModelApiSettings
from model_service.main import create_app
from model_service.seed import seed


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> ModelApiSettings:
    """Hiçbir yere bağlanmayan ayarlar. .env okunmaz, test CI'dakiyle aynı koşulda çalışır."""
    monkeypatch.setenv("MODEL_DATABASE_URL", "postgresql+psycopg://yok@127.0.0.1:1/yok")
    monkeypatch.setenv("KEYCLOAK_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("KEYCLOAK_ISSUER", "http://127.0.0.1:1/realms/codit")
    monkeypatch.setenv("LITELLM_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "yok")
    monkeypatch.setenv("MODEL_REDIS_URL", "redis://127.0.0.1:1")
    return ModelApiSettings(_env_file=None)


class _FakeVerifier:
    """İmzayı geçerli sayar ve token'da bu bilgilerin yazdığını söyler."""

    def __init__(self, user_id: uuid.UUID, roles: list[str]) -> None:
        self._claims = {"uid": str(user_id), "wids": [str(uuid.uuid4())], "roles": roles}

    async def verify(self, token: str) -> dict[str, Any]:
        return {"sub": "kc", **self._claims}


@pytest.fixture
def admin_id() -> uuid.UUID:
    return uuid.UUID("018f0000-0000-7000-8000-000000000001")


@pytest.fixture
def litellm_transport() -> httpx2.AsyncBaseTransport | None:
    """LiteLLM'in yerine geçer. Ona istek gönderen testler bunu kendi sahtesiyle değiştirir."""
    return None


@pytest.fixture
def admin_app(
    settings: ModelApiSettings,
    empty_database_url: str,
    litellm_transport: httpx2.AsyncBaseTransport | None,
) -> FastAPI:
    """Gerçek uygulama, tabloları açılmış boş bir PostgreSQL ile."""
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    engine.dispose()
    return create_app(
        settings.model_copy(update={"database_url": SecretStr(empty_database_url)}),
        litellm_transport=litellm_transport,
    )


@pytest.fixture
def sign_in(admin_app: FastAPI, admin_id: uuid.UUID) -> Callable[[list[str]], None]:
    """Sonraki istekler bu rolleri taşıyan kullanıcıdan gelmiş sayılır."""

    def sign_in(roles: list[str]) -> None:
        admin_app.state.token_verifier = _FakeVerifier(admin_id, roles)

    return sign_in


@pytest.fixture
def admin_client(admin_app: FastAPI, sign_in: Callable[[list[str]], None]) -> Iterator[TestClient]:
    """Admin olarak giriş yapmış istemci."""
    sign_in(["user", "admin"])
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    headers = {"Authorization": "Bearer t-1"}
    with TestClient(admin_app, backend_options=options, headers=headers) as client:
        yield client


@pytest.fixture
def seeded(empty_database_url: str, admin_client: TestClient) -> None:
    """Dört sahte model. default ve trial kuralları fake-chat'i gösterir."""
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        seed(connection)
    engine.dispose()
