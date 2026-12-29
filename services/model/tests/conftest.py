"""model testlerinin ortak fixture'ları."""

import asyncio
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import AbstractContextManager, contextmanager
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Connection, Engine, create_engine, text, update

from model_service.adapters.tables import metadata, models
from model_service.config import ModelApiSettings
from model_service.main import create_app
from model_service.seed import seed

type Blocked = Callable[..., AbstractContextManager[list[Future[httpx2.Response]]]]


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> ModelApiSettings:
    """Hiçbir yere bağlanmayan ayarlar. .env okunmaz, test CI'dakiyle aynı koşulda çalışır."""
    monkeypatch.setenv("MODEL_DATABASE_URL", "postgresql+psycopg://yok@127.0.0.1:1/yok")
    monkeypatch.setenv("KEYCLOAK_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("KEYCLOAK_ISSUER", "http://127.0.0.1:1/realms/codit")
    monkeypatch.setenv("LITELLM_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("LITELLM_MODEL_KEY", "yok")
    monkeypatch.setenv("LITELLM_PROVIDER_KEYS_KEY", "yazan")
    monkeypatch.setenv("MODEL_REDIS_URL", "redis://127.0.0.1:1")
    return ModelApiSettings(_env_file=None)


class _FakeVerifier:
    """İmzayı geçerli sayar ve token'da bu bilgilerin yazdığını söyler."""

    def __init__(self, user_id: uuid.UUID, roles: list[str]) -> None:
        self._claims = {
            "uid": str(user_id),
            "wids": [str(uuid.uuid4())],
            "roles": roles,
            "acr": "mfa",
        }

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
def provider_transport() -> httpx2.AsyncBaseTransport | None:
    """Anahtarın denendiği sağlayıcıların yerine geçer. Verilmezse istek hata olur."""

    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError(f"Test gerçek sağlayıcıya gitmeye çalıştı: {request.url.host}")

    return httpx2.MockTransport(refuse)


@pytest.fixture
def admin_app(
    settings: ModelApiSettings,
    empty_database_url: str,
    litellm_transport: httpx2.AsyncBaseTransport | None,
    provider_transport: httpx2.AsyncBaseTransport | None,
) -> FastAPI:
    """Gerçek uygulama, tabloları açılmış boş bir PostgreSQL ile."""
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    engine.dispose()
    return create_app(
        settings.model_copy(update={"database_url": SecretStr(empty_database_url)}),
        litellm_transport=litellm_transport,
        provider_transport=provider_transport,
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
    """Sahte modeller, hepsi açık. default ve trial fake-chat'i, image fake-image'ı gösterir."""
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        seed(connection)
        connection.execute(update(models).values(status="active", deactivated_at=None))
    engine.dispose()


@pytest.fixture
def engine(empty_database_url: str) -> Iterator[Engine]:
    """Uygulamanın kullandığı veritabanına testin kendi bağlantısı."""
    engine = create_engine(empty_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def blocked(engine: Engine) -> Blocked:
    """Testin işlemi açıkken istekleri sırayla gönderir ve hepsi kilitte bekleyince bloğa girer.

    Bloktan çıkınca testin işlemi commit edilir, istekler de devam eder.
    """
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )

    @contextmanager
    def blocked(
        other: Callable[[Connection], None], *requests: Callable[[], httpx2.Response]
    ) -> Iterator[list[Future[httpx2.Response]]]:
        answers: list[Future[httpx2.Response]] = []
        auto = engine.execution_options(isolation_level="AUTOCOMMIT")
        with (
            ThreadPoolExecutor(len(requests)) as pool,
            engine.connect() as connection,
            auto.connect() as observer,
        ):
            other(connection)
            for request in requests:
                answers.append(pool.submit(request))
                deadline = time.monotonic() + 10
                while observer.scalar(waiting) != len(answers):
                    assert not answers[-1].done(), f"istek beklemedi: {answers[-1].result()}"
                    assert time.monotonic() < deadline, "istek kilitte beklemedi"
                    time.sleep(0.02)
            yield answers
            connection.commit()

    return blocked
