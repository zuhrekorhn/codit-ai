"""Modelin tek bir anahtarda açılıp kapatılması: gerçek uygulama ve PostgreSQL ile."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx2
import pytest
from codit_platform.db import create_engine
from fake_provider_keys import InMemoryRests
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.provider_key_names import SqlProviderKeyNames
from model_service.adapters.tables import audit_logs, metadata, models, provider_keys
from model_service.application.choose_key import KeyChooser
from model_service.domain.eval_run import AskedModel
from model_service.seed import FAKE_MODEL_ID, seed

URL = "/v1/admin/providers/openai"
CLOSED = "provider.key_model_closed"
OPENED = "provider.key_model_opened"


class FakeLiteLLM:
    """Dolu yuvalar ve anahtarların açtığı modeller."""

    def __init__(self) -> None:
        self.opened = ["openai/gpt-7", "openai-2/gpt-7"]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v1/models":
            return httpx2.Response(200, json={"data": [{"id": name} for name in self.opened]})
        slots = [{"credential_name": name} for name in ("openai", "openai-2")]
        return httpx2.Response(200, json={"credentials": slots})


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def litellm_transport(litellm: FakeLiteLLM) -> httpx2.MockTransport:
    return httpx2.MockTransport(litellm)


def _model(engine: Engine, code: str) -> str:
    """Sahte bir modeli OpenAI'ın açık modeli yapar ve kimliğini döner."""
    values = {"provider": "openai", "gateway_model_name": "openai/gpt-7"}
    with engine.begin() as connection:
        connection.execute(update(models).where(models.c.code == code).values(**values))
        return str(connection.scalar(select(models.c.id).where(models.c.code == code)))


def _status(engine: Engine, model_id: str) -> str | None:
    with engine.connect() as connection:
        query = select(models.c.status).where(models.c.id == uuid.UUID(model_id))
        status: str | None = connection.scalar(query)
        return status


def _records(engine: Engine) -> list[tuple[str, Any]]:
    query = select(audit_logs.c.action, audit_logs.c.after).order_by(audit_logs.c.id)
    with engine.connect() as connection:
        rows = connection.execute(query.where(audit_logs.c.target_type == "provider"))
        return [(row.action, row.after) for row in rows]


def _keys(client: TestClient) -> list[str]:
    return [item["key_id"] for item in _access(client)]


def _access(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get(f"{URL}/key-models").json()["items"]
    return items


def _set(client: TestClient, key: str, model: str, is_open: bool, **more: bool) -> httpx2.Response:
    return client.put(f"{URL}/keys/{key}/models/{model}", json={"is_open": is_open, **more})


@pytest.mark.usefixtures("seeded")
def test_model_tek_anahtarda_kapanir_ve_yeniden_acilir(
    admin_client: TestClient, engine: Engine
) -> None:
    model = _model(engine, "fake-slow")
    first, second = _keys(admin_client)

    assert _set(admin_client, first, model, is_open=False).status_code == 204
    # İkinci istek hiçbir şeyi değiştirmez, kayda da geçmez.
    assert _set(admin_client, first, model, is_open=False).status_code == 204

    assert _access(admin_client) == [
        {"key_id": first, "model_ids": [model], "closed_model_ids": [model]},
        {"key_id": second, "model_ids": [model], "closed_model_ids": []},
    ]
    assert _status(engine, model) == "active"
    assert _set(admin_client, first, model, is_open=True).status_code == 204
    assert _access(admin_client)[0]["closed_model_ids"] == []
    actions = _records(engine)
    assert [action for action, _ in actions] == [CLOSED, OPENED]
    assert actions[0][1]["key_name"] == "Anahtar 1"
    assert actions[0][1]["model_name"]


@pytest.mark.usefixtures("seeded")
def test_son_isaret_onay_ister_ve_modeli_kapatir(admin_client: TestClient, engine: Engine) -> None:
    model = _model(engine, "fake-slow")
    first, second = _keys(admin_client)
    _set(admin_client, first, model, is_open=False)

    refused = _set(admin_client, second, model, is_open=False)

    assert (refused.status_code, refused.json()["code"]) == (409, "models_would_close")
    assert [item["model_id"] for item in refused.json()["models"]] == [model]
    assert _access(admin_client)[1]["closed_model_ids"] == []
    accepted = _set(admin_client, second, model, is_open=False, close_models=True)
    assert accepted.status_code == 204
    assert _status(engine, model) == "inactive"


@pytest.mark.usefixtures("seeded")
def test_kuraldaki_modelin_son_isareti_onayla_da_kalkmaz(
    admin_client: TestClient, engine: Engine
) -> None:
    model = _model(engine, "fake-chat")
    first, second = _keys(admin_client)
    _set(admin_client, first, model, is_open=False)

    refused = _set(admin_client, second, model, is_open=False, close_models=True)

    assert (refused.status_code, refused.json()["code"]) == (409, "provider_in_use")
    assert _access(admin_client)[1]["closed_model_ids"] == []


@pytest.mark.usefixtures("seeded")
def test_yedegi_izinsiz_olan_anahtar_uyarisiz_kapanmaz(
    admin_client: TestClient, engine: Engine
) -> None:
    model = _model(engine, "fake-slow")
    first, second = _keys(admin_client)
    _set(admin_client, first, model, is_open=False)

    # Modeli yalnızca ikinci anahtar çalıştırıyor. İlkini kapatmak hiçbir modeli durdurmaz.
    refused = admin_client.patch(f"{URL}/keys/{second}", json={"is_active": False})
    allowed = admin_client.patch(f"{URL}/keys/{first}", json={"is_active": False})

    assert (refused.status_code, refused.json()["code"]) == (409, "models_would_close")
    assert allowed.status_code == 200


@pytest.mark.usefixtures("seeded")
def test_anahtarin_acmadigi_model_isaretlenemez(
    admin_client: TestClient, engine: Engine, litellm: FakeLiteLLM
) -> None:
    model = _model(engine, "fake-slow")
    first, _ = _keys(admin_client)
    _set(admin_client, first, model, is_open=False)
    litellm.opened = ["openai-2/gpt-7"]

    refused = _set(admin_client, first, model, is_open=True)

    assert (refused.status_code, refused.json()["code"]) == (409, "model_not_opened")


@pytest.mark.usefixtures("seeded")
def test_olmayan_anahtar_ya_da_model_bulunamaz(admin_client: TestClient, engine: Engine) -> None:
    model = _model(engine, "fake-slow")
    first, _ = _keys(admin_client)

    assert _set(admin_client, str(uuid.uuid4()), model, is_open=False).status_code == 404
    assert _set(admin_client, first, str(uuid.uuid4()), is_open=False).status_code == 404


class TestSecim:
    """Kapatılan modelin istekleri başka anahtarla gider."""

    pytestmark = pytest.mark.anyio

    @pytest.fixture
    def anyio_backend(self) -> tuple[str, dict[str, Any]]:
        # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
        return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}

    @pytest.fixture
    async def database(self, empty_database_url: str) -> AsyncIterator[AsyncEngine]:
        engine = create_engine(empty_database_url)
        async with engine.begin() as connection:
            await connection.run_sync(metadata.create_all)
            await connection.run_sync(seed)
        yield engine
        await engine.dispose()

    async def test_suren_sohbet_izinli_anahtara_gecer(self, database: AsyncEngine) -> None:
        ids: Sequence[uuid.UUID] = [uuid.uuid4(), uuid.uuid4()]
        async with database.begin() as connection:
            for number, key_id in enumerate(ids, start=1):
                row = {"id": key_id, "provider": "openai", "slot": number, "name": f"H{number}"}
                await connection.execute(insert(provider_keys).values(row))
        names = SqlProviderKeyNames(database)
        chooser = KeyChooser(names, InMemoryRests())
        model = AskedModel(FAKE_MODEL_ID, "openai", "openai/gpt-7")
        other = AskedModel(uuid.uuid4(), "openai", "openai/gpt-8")
        conversation = uuid.uuid4()
        used = (await chooser.routes(model, conversation))[0].key_id
        assert used is not None

        await names.set_model_open(used, model.id, is_open=False)

        routes = await chooser.routes(model, conversation)
        assert [route.key_id for route in routes] == [key for key in ids if key != used]
        # Aynı anahtar diğer modellerde kullanılmaya devam eder.
        assert (await chooser.routes(other, conversation))[0].key_id == used
