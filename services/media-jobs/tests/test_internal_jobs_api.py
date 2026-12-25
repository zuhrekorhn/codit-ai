"""createJob ve getJobByMessage: gerçek uygulama ve PostgreSQL ile. Keycloak, model ve
billing sahtedir (httpx MockTransport)."""

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx2
import pytest
from codit_platform.db import create_engine
from httpx2 import ASGITransport, AsyncClient
from jsonschema import Draft202012Validator
from media_rows import job_row, upload_row
from referencing import Registry, Resource
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.tables import (
    deleted_accounts,
    deleted_conversations,
    job_cancellations,
    media_files,
    media_jobs,
    metadata,
    outbox,
)
from media_jobs_service.application.create_job import Limits
from media_jobs_service.config import MediaJobsApiSettings
from media_jobs_service.main import create_app

pytestmark = pytest.mark.anyio

URL = "/internal/jobs"
EVENTS = Path(__file__).resolve().parents[3] / "contracts" / "events"
MODEL, RESERVATION = uuid.uuid4(), uuid.uuid4()
COST: dict[str, Any] = {
    "model_id": str(MODEL),
    "gateway_model_name": "gorsel-model",
    "kind": "image",
    "options": {"aspect": "square", "quality": "low"},
    "size": "1024x1024",
    "width": 1024,
    "height": 1024,
    "pricing": "token",
    "input_per_mtok": 500_000_000,
    "output_per_mtok": 3_000_000_000,
    "unit": None,
    "unit_price": None,
    "expected_output_tokens": 1056,
    "measured": True,
    "estimated_input_tokens": 90,
    "typical_input_tokens": 90,
    "estimated_cost": 3_213_000,
    "typical_cost": 3_213_000,
}


class Services:
    """Keycloak, model ve billing. Cevaplar testte değiştirilir, gelen istekler saklanır."""

    def __init__(self) -> None:
        self.cost: tuple[int, Any] = (200, COST)
        self.reserve: tuple[int, Any] = (200, {"reservation_id": str(RESERVATION)})
        self.cancel_status = 204
        self.token_requests: list[dict[str, list[str]]] = []
        self.estimates: list[dict[str, Any]] = []
        self.reserves: list[dict[str, Any]] = []
        self.cancels: list[dict[str, Any]] = []
        # Doluysa model ya da billing cevaptan önce bunu bekler.
        self.model_gate: asyncio.Event | None = None
        self.reserve_gate: asyncio.Event | None = None
        self.reserve_arrived = asyncio.Event()
        self.second_reserve_arrived = asyncio.Event()

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        host, path = request.url.host, request.url.path
        if host == "keycloak":
            self.token_requests.append(parse_qs(request.content.decode()))
            return httpx2.Response(200, json={"access_token": "svc", "expires_in": 300})
        assert request.headers["authorization"] == "Bearer svc"
        body = json.loads(request.content)
        if path == "/internal/media/estimate":
            self.estimates.append(body)
            if self.model_gate is not None:
                await self.model_gate.wait()
            return httpx2.Response(self.cost[0], json=self.cost[1])
        if path == "/internal/reservations/cancel":
            self.cancels.append(body)
            return httpx2.Response(self.cancel_status)
        assert path == "/internal/reservations"
        self.reserves.append(body)
        self.reserve_arrived.set()
        if len(self.reserves) >= 2:
            self.second_reserve_arrived.set()
        if self.reserve_gate is not None:
            await self.reserve_gate.wait()
        return httpx2.Response(self.reserve[0], json=self.reserve[1], headers={"Retry-After": "90"})


class _FakeVerifier:
    def __init__(self, claims: dict[str, Any]) -> None:
        self._claims = claims

    async def verify(self, token: str) -> dict[str, Any]:
        return {"sub": "kc", **self._claims}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def services() -> Services:
    return Services()


type Connect = Callable[..., AbstractAsyncContextManager[AsyncClient]]


@pytest.fixture
def connect(engine: AsyncEngine, services: Services) -> Connect:
    @asynccontextmanager
    async def connect(
        claims: dict[str, Any] | None = None, limits: Limits | None = None
    ) -> AsyncIterator[AsyncClient]:
        settings = MediaJobsApiSettings.model_validate(
            {
                "MEDIA_JOBS_DATABASE_URL": engine.url.render_as_string(hide_password=False),
                "KEYCLOAK_URL": "http://keycloak",
                "KEYCLOAK_ISSUER": "http://keycloak/realms/codit",
                "KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET": "sir",
                "MODEL_URL": "http://model",
                "BILLING_URL": "http://billing",
                "MEDIA_JOBS_STORAGE_ENDPOINT": "http://127.0.0.1:1",
                "MEDIA_JOBS_STORAGE_ACCESS_KEY": "yok",
                "MEDIA_JOBS_STORAGE_SECRET_KEY": "yok",
                "REQUIRED_CONSENTS": "terms:v1",
                "MEDIA_JOBS_MASTER_KEYS": "mk1=" + "A" * 43 + "=",
                "LITELLM_URL": "http://litellm",
                "LITELLM_MEDIA_JOBS_KEY": "sk-yok",
            }
        )
        app = create_app(
            settings,
            transport=httpx2.MockTransport(services),
            limits=limits or Limits(max_open_jobs=50),
        )
        app.state.token_verifier = _FakeVerifier(claims or {"azp": "chat"})
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app),
                base_url="http://media-jobs",
                headers={"Authorization": "Bearer t-1"},
            ) as client,
        ):
            yield client

    return connect


@pytest.fixture
async def chat(connect: Connect) -> AsyncIterator[AsyncClient]:
    async with connect() as client:
        yield client


def _body(**changes: Any) -> dict[str, Any]:
    return {
        "message_id": str(uuid.uuid4()),
        "conversation_id": str(uuid.uuid4()),
        "workspace_id": str(uuid.uuid4()),
        "user_id": str(uuid.uuid4()),
        "model_id": None,
        "kind": "image",
        "options": {"aspect": "square", "quality": "low"},
        "prompt_bytes": 40,
    } | changes


async def _rows(engine: AsyncEngine) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        return [dict(row) for row in (await connection.execute(select(media_jobs))).mappings()]


def _problem(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


async def test_is_acilir_ve_yer_ayrilir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()

    response = await chat.post(URL, json=body)

    assert response.status_code == 201
    job = response.json()
    assert job == {
        "id": job["id"],
        "message_id": body["message_id"],
        "conversation_id": body["conversation_id"],
        "workspace_id": body["workspace_id"],
        "model_id": str(MODEL),
        "kind": "image",
        "options": body["options"],
        "status": "reserved",
        "error_code": None,
        "estimated_cost": 3_213_000,
        "cost": None,
        "platform_cost": None,
        "file_ids": [],
        "created_at": job["created_at"],
        "started_at": None,
        "finished_at": None,
    }
    assert services.estimates == [
        {
            "kind": "image",
            "model_id": None,
            "options": body["options"],
            "prompt_bytes": 40,
            "conversation_id": body["conversation_id"],
        }
    ]
    assert services.reserves == [
        {
            "source": "media",
            "ref_id": job["id"],
            "workspace_id": body["workspace_id"],
            "trial_session_id": None,
            "kind": "image",
            "estimated_cost": 3_213_000,
            "max_duration_seconds": 300,
        }
    ]
    [row] = await _rows(engine)
    assert (row["status"], row["reservation_id"], row["requested_model_id"]) == (
        "reserved",
        RESERVATION,
        None,
    )
    # Servis token'ı media-jobs istemcisiyle alınır.
    assert services.token_requests[0]["client_id"] == ["media-jobs"]


async def test_ayni_istek_ayni_isi_doner(chat: AsyncClient, services: Services) -> None:
    body = _body()
    first = await chat.post(URL, json=body)

    again = await chat.post(URL, json=body)

    assert again.status_code == 200
    assert again.json() == first.json()
    assert (len(services.estimates), len(services.reserves)) == (1, 1)


@pytest.mark.parametrize(
    "change",
    [
        {"prompt_bytes": 41},
        {"model_id": str(MODEL)},
        {"options": {"aspect": "portrait", "quality": "low"}},
    ],
    ids=["bayt", "açık model", "ayarlar"],
)
async def test_farkli_govdeyle_gelen_istek_reddedilir(
    chat: AsyncClient, change: dict[str, Any]
) -> None:
    body = _body()
    await chat.post(URL, json=body)

    response = await chat.post(URL, json=body | change)

    assert _problem(response) == (409, "job_conflict")


async def test_iptal_izi_varsa_is_acilmaz(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    async with engine.begin() as connection:
        await connection.execute(insert(job_cancellations).values(message_id=body["message_id"]))

    response = await chat.post(URL, json=body)

    assert _problem(response) == (409, "job_cancelled")
    assert services.estimates == []


@pytest.mark.parametrize(
    ("status", "answer", "extra"),
    [
        (
            402,
            {"code": "insufficient_credit", "available_cost": 0, "required_cost": 3_213_000},
            {"available_cost": 0, "required_cost": 3_213_000},
        ),
        (
            429,
            {"code": "daily_spending_limit_reached", "available_cost": None},
            {"available_cost": None},
        ),
        (409, {"code": "workspace_closed"}, {}),
    ],
    ids=["kredi", "fren", "kapalı alan"],
)
async def test_billingin_reddi_aynen_doner_ve_satir_kalmaz(
    chat: AsyncClient,
    engine: AsyncEngine,
    services: Services,
    status: int,
    answer: dict[str, Any],
    extra: dict[str, Any],
) -> None:
    services.reserve = (status, answer)

    response = await chat.post(URL, json=_body())

    assert _problem(response) == (status, answer["code"])
    assert {k: response.json()[k] for k in extra} == extra
    if status == 429:
        assert response.headers["retry-after"] == "90"
    assert await _rows(engine) == []


async def test_kullanilamayan_model_satir_birakmaz(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    services.cost = (422, {"code": "model_not_available"})

    response = await chat.post(URL, json=_body(model_id=str(uuid.uuid4())))

    assert _problem(response) == (422, "model_not_available")
    assert services.reserves == []
    assert await _rows(engine) == []


async def test_billing_cevap_vermezse_is_bekler_ve_tekrarla_tamamlanir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    services.reserve = (503, {"code": "service_unavailable"})

    first = await chat.post(URL, json=body)

    assert _problem(first) == (503, "service_unavailable")
    [row] = await _rows(engine)
    assert row["status"] == "reserving"

    services.reserve = (200, {"reservation_id": str(RESERVATION)})
    again = await chat.post(URL, json=body)

    assert (again.status_code, again.json()["status"]) == (200, "reserved")
    # Tekrar saklanan değerlerle gider: aynı iş, aynı tutar. model'e yeniden gidilmez.
    assert {r["ref_id"] for r in services.reserves} == {str(row["id"])}
    assert len(services.estimates) == 1


async def test_genel_sinir_doluysa_yeni_is_acilmaz(
    connect: Connect, engine: AsyncEngine, services: Services
) -> None:
    async with connect(limits=Limits(max_open_jobs=1)) as client:
        body = _body()
        assert (await client.post(URL, json=body)).status_code == 201

        full = await client.post(URL, json=_body())
        # Açılmış işin tekrarı sınıra takılmaz.
        again = await client.post(URL, json=body)

    assert _problem(full) == (503, "service_unavailable")
    assert again.status_code == 200
    assert len(await _rows(engine)) == 1


@pytest.mark.parametrize("hangs", ["model", "billing"])
async def test_cevap_gelmezse_son_tarihte_503_doner(
    connect: Connect, engine: AsyncEngine, services: Services, hangs: str
) -> None:
    gate = asyncio.Event()
    if hangs == "model":
        services.model_gate = gate
    else:
        services.reserve_gate = gate
    # Süre veritabanına ilk bağlantıyı da kapsar. Kısa olursa yavaş makinede billing'e gidilmeden
    # dolar ve satır hiç yazılmaz.
    limits = Limits(max_open_jobs=50, network_seconds=1.5, total_seconds=3)
    started = time.monotonic()

    async with connect(limits=limits) as client:
        response = await client.post(URL, json=_body())
    gate.set()

    assert _problem(response) == (503, "service_unavailable")
    assert time.monotonic() - started < 4
    # Model beklenirken satır yazılmadı. billing beklenirken yazıldı ve reserving kaldı.
    assert [r["status"] for r in await _rows(engine)] == ([] if hangs == "model" else ["reserving"])


async def test_ayni_anda_gelen_iki_istek_tek_is_ve_tek_rezerv_birakir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    services.reserve_gate = asyncio.Event()

    async def release_when_both_arrive() -> None:
        await services.second_reserve_arrived.wait()
        assert services.reserve_gate is not None
        services.reserve_gate.set()

    responses = await asyncio.gather(
        chat.post(URL, json=body), chat.post(URL, json=body), release_when_both_arrive()
    )

    statuses = sorted(r.status_code for r in responses[:2])
    assert statuses == [200, 201]
    assert services.cancels == []
    [row] = await _rows(engine)
    assert (row["status"], row["reservation_id"]) == ("reserved", RESERVATION)


async def test_rezerv_beklenirken_silinen_isin_yeri_geri_verilir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    services.reserve_gate = asyncio.Event()

    async def delete_then_release() -> None:
        await services.reserve_arrived.wait()
        # Aynı anda gelen bir 402 satırı sildi.
        async with engine.begin() as connection:
            await connection.execute(delete(media_jobs))
        assert services.reserve_gate is not None
        services.reserve_gate.set()

    response, _ = await asyncio.gather(chat.post(URL, json=_body()), delete_then_release())

    assert _problem(response) == (503, "service_unavailable")
    assert services.cancels == [{"source": "media", "ref_id": services.reserves[0]["ref_id"]}]


async def test_rezerv_beklenirken_kapanan_is_son_haliyle_doner(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    services.reserve_gate = asyncio.Event()

    async def close_then_release() -> None:
        await services.reserve_arrived.wait()
        # cancelJob ya da süpürme işi rezervi gelmeden kapattı.
        async with engine.begin() as connection:
            await connection.execute(
                update(media_jobs).values(
                    status="failed",
                    error_code="not_started",
                    cost=0,
                    platform_cost=0,
                    finished_at=func.now(),
                )
            )
        assert services.reserve_gate is not None
        services.reserve_gate.set()

    response, _ = await asyncio.gather(chat.post(URL, json=_body()), close_then_release())

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["error_code"]) == ("failed", "not_started")
    # Kapatan taraf rezervin kimliğini bilmiyordu. Yer bu istekte geri verilir.
    assert services.cancels == [{"source": "media", "ref_id": response.json()["id"]}]


async def test_geri_verilemeyen_yer_uyari_yazar(
    chat: AsyncClient,
    engine: AsyncEngine,
    services: Services,
    caplog: pytest.LogCaptureFixture,
) -> None:
    services.reserve_gate = asyncio.Event()
    services.cancel_status = 503

    async def delete_then_release() -> None:
        await services.reserve_arrived.wait()
        async with engine.begin() as connection:
            await connection.execute(delete(media_jobs))
        assert services.reserve_gate is not None
        services.reserve_gate.set()

    with caplog.at_level(logging.WARNING):
        response, _ = await asyncio.gather(chat.post(URL, json=_body()), delete_then_release())

    assert response.status_code == 503
    assert "media.reservation_cancel_failed" in [r.getMessage() for r in caplog.records]


@pytest.mark.parametrize(
    "change",
    [
        {"prompt_bytes": 0},
        {"prompt_bytes": 16_001},
        {"prompt_bytes": "40"},
        {"kind": "video"},
        {"options": {"aspect": "square", "quality": "low", "prompt": "metin"}},
        {"options": {"aspect": "square", "quality": "high"}},
    ],
    ids=["bayt 0", "bayt fazla", "bayt metin", "video", "fazla ayar", "kalite"],
)
async def test_gecersiz_govde_reddedilir(
    chat: AsyncClient, services: Services, change: dict[str, Any]
) -> None:
    response = await chat.post(URL, json=_body(**change))

    assert _problem(response) == (422, "validation_failed")
    assert services.estimates == []


async def test_model_id_alani_zorunlu(chat: AsyncClient) -> None:
    body = _body()
    del body["model_id"]

    assert _problem(await chat.post(URL, json=body)) == (422, "validation_failed")


@pytest.mark.parametrize(
    "claims",
    [{"azp": "media-jobs"}, {"azp": "billing"}, {"uid": str(uuid.uuid4()), "roles": ["user"]}],
    ids=["kendisi", "başka servis", "kullanıcı"],
)
async def test_uclari_yalnizca_chat_cagirir(connect: Connect, claims: dict[str, Any]) -> None:
    async with connect(claims) as client:
        created = await client.post(URL, json=_body())
        read = await client.get(f"{URL}/by-message/{uuid.uuid4()}")

    assert _problem(created) == (403, "forbidden")
    assert _problem(read) == (403, "forbidden")


async def test_mesajin_isi_okunur(chat: AsyncClient) -> None:
    body = _body()
    created = (await chat.post(URL, json=body)).json()

    response = await chat.get(f"{URL}/by-message/{body['message_id']}")

    assert (response.status_code, response.json()) == (200, created)


async def test_tamamlanan_isin_dosyalari_doner(chat: AsyncClient, engine: AsyncEngine) -> None:
    body = _body()
    job_id = uuid.UUID((await chat.post(URL, json=body)).json()["id"])
    file_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs).values(
                status="completed",
                started_at=func.now(),
                file_id=file_id,
                finished_at=func.now(),
                cost=3_000_000,
                platform_cost=0,
            )
        )
        await connection.execute(
            insert(media_files).values(
                id=file_id,
                job_id=job_id,
                workspace_id=body["workspace_id"],
                conversation_id=body["conversation_id"],
                origin="generated",
                object_key=f"{body['workspace_id']}/{file_id}",
                content_type="image/png",
                size_bytes=100,
                width=1024,
                height=1024,
                key_encrypted=b"k" * 61,
                master_key_id="mk1",
                created_at=datetime.now(UTC),
            )
        )

    job = (await chat.get(f"{URL}/by-message/{body['message_id']}")).json()

    assert (job["status"], job["file_ids"], job["cost"]) == ("completed", [str(file_id)], 3_000_000)


async def test_acilmamis_ya_da_iptal_edilmis_is_bulunmaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    cancelled = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(insert(job_cancellations).values(message_id=cancelled))

    for message_id in (uuid.uuid4(), cancelled):
        response = await chat.get(f"{URL}/by-message/{message_id}")
        assert _problem(response) == (404, "not_found")


async def _events(engine: AsyncEngine) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        rows = (await connection.execute(select(outbox).order_by(outbox.c.created_at))).mappings()
        return [dict(row) for row in rows]


def _schema_errors(event_type: str, payload: dict[str, Any]) -> list[str]:
    def load(name: str) -> Any:
        return json.loads((EVENTS / name).read_text(encoding="utf-8"))

    names = ["envelope.schema.json", "media.completed.v1.json", "media.failed.v1.json"]
    registry = Registry().with_resources((n, Resource.from_contents(load(n))) for n in names)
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


async def _cancel(client: AsyncClient, message_id: str) -> httpx2.Response:
    return await client.post(f"{URL}/cancel", json={"message_id": message_id})


async def test_iptal_isi_kapatir_olay_yazar_ve_yeri_geri_verir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    job = (await chat.post(URL, json=body)).json()

    response = await _cancel(chat, body["message_id"])

    assert response.status_code == 204
    [row] = await _rows(engine)
    assert (row["status"], row["error_code"], row["cost"], row["platform_cost"]) == (
        "failed",
        "not_started",
        0,
        0,
    )
    assert row["finished_at"] is not None
    [event] = await _events(engine)
    assert event["event_type"] == "media.failed"
    payload = event["payload"]
    assert _schema_errors("media.failed", payload) == []
    assert (payload["job_id"], payload["reservation_id"], payload["error_code"]) == (
        job["id"],
        str(RESERVATION),
        "not_started",
    )
    assert (payload["cost"], payload["platform_cost"], payload["latency_ms"]) == (0, 0, None)
    assert services.cancels == [{"source": "media", "ref_id": job["id"]}]


async def test_rezervi_gelmemis_is_rezervsiz_kapanir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    services.reserve = (503, {"code": "service_unavailable"})
    await chat.post(URL, json=body)

    assert (await _cancel(chat, body["message_id"])).status_code == 204

    [event] = await _events(engine)
    assert event["payload"]["reservation_id"] is None
    assert _schema_errors("media.failed", event["payload"]) == []
    # Rezerv belki yolda kayboldu. İptal (media, job_id) ile gider ve izini bırakır.
    assert services.cancels == [{"source": "media", "ref_id": event["payload"]["job_id"]}]


async def test_is_yokken_gelen_iptal_iz_birakir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()

    assert (await _cancel(chat, body["message_id"])).status_code == 204
    assert (await _cancel(chat, body["message_id"])).status_code == 204

    async with engine.connect() as connection:
        traces = (await connection.execute(select(job_cancellations))).all()
    assert len(traces) == 1
    assert services.cancels == []
    assert await _events(engine) == []
    assert _problem(await chat.post(URL, json=body)) == (409, "job_cancelled")


async def test_tekrar_gelen_iptal_yeri_yeniden_geri_verir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    await chat.post(URL, json=body)
    await _cancel(chat, body["message_id"])

    assert (await _cancel(chat, body["message_id"])).status_code == 204

    assert len(services.cancels) == 2
    # İkinci iptal işi değiştirmez, ikinci olay yazmaz.
    assert len(await _events(engine)) == 1


async def test_billinge_ulasilamazsa_503_doner_ve_is_yine_kapanir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    await chat.post(URL, json=body)
    services.cancel_status = 503

    first = await _cancel(chat, body["message_id"])

    assert _problem(first) == (503, "service_unavailable")
    assert [r["status"] for r in await _rows(engine)] == ["failed"]
    services.cancel_status = 204
    assert (await _cancel(chat, body["message_id"])).status_code == 204
    assert len(services.cancels) == 2


async def test_baslamis_is_iptal_edilemez(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    await chat.post(URL, json=body)
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs).values(status="running", started_at=func.now(), file_id=uuid.uuid4())
        )

    response = await _cancel(chat, body["message_id"])

    assert _problem(response) == (409, "job_started")
    assert [r["status"] for r in await _rows(engine)] == ["running"]
    assert services.cancels == []
    assert await _events(engine) == []


async def test_bitmis_ise_iptal_dokunmaz(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    await chat.post(URL, json=body)
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs).values(
                status="failed",
                error_code="provider_error",
                started_at=func.now(),
                file_id=uuid.uuid4(),
                finished_at=func.now(),
                cost=0,
                platform_cost=0,
            )
        )

    assert (await _cancel(chat, body["message_id"])).status_code == 204

    assert [r["error_code"] for r in await _rows(engine)] == ["provider_error"]
    assert services.cancels == []


async def test_rezerv_beklenirken_gelen_iptal_isi_kapatir(
    chat: AsyncClient, engine: AsyncEngine, services: Services
) -> None:
    body = _body()
    services.reserve_gate = asyncio.Event()

    async def cancel_then_release() -> httpx2.Response:
        await services.reserve_arrived.wait()
        cancelled = await _cancel(chat, body["message_id"])
        assert services.reserve_gate is not None
        services.reserve_gate.set()
        return cancelled

    created, cancelled = await asyncio.gather(chat.post(URL, json=body), cancel_then_release())

    assert cancelled.status_code == 204
    assert (created.status_code, created.json()["status"]) == (200, "failed")
    # Tek olay, rezervsiz. Yer iptal ucuyla, sonra rezerv cevabını alan istekle geri verilir.
    [event] = await _events(engine)
    assert event["payload"]["reservation_id"] is None
    assert {c["ref_id"] for c in services.cancels} == {created.json()["id"]}


async def test_iptal_govdesi_denetlenir(chat: AsyncClient) -> None:
    for body in ({}, {"message_id": "kimlik değil"}):
        response = await chat.post(f"{URL}/cancel", json=body)
        assert _problem(response) == (422, "validation_failed")


async def test_iptali_yalnizca_chat_cagirir(connect: Connect) -> None:
    async with connect({"azp": "media-jobs"}) as client:
        response = await _cancel(client, str(uuid.uuid4()))

    assert _problem(response) == (403, "forbidden")


# listConversationsWithMedia: chat'in günlük karşılaştırması için görselli sohbetler.

CONVERSATIONS = "/internal/conversations"
DAY_AGO = "2026-12-20T12:00:00Z"


async def _old_job(engine: AsyncEngine, workspace_id: uuid.UUID) -> uuid.UUID:
    conversation_id = uuid.uuid4()
    job_id = await job_row(engine, workspace_id, conversation_id=conversation_id)
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs)
            .where(media_jobs.c.id == job_id)
            .values(created_at=datetime(2026, 12, 19, tzinfo=UTC))
        )
    return conversation_id


async def _listed(client: AsyncClient, **params: Any) -> list[tuple[str, str]]:
    response = await client.get(CONVERSATIONS, params={"created_before": DAY_AGO, **params})
    assert response.status_code == 200
    return [(item["conversation_id"], item["workspace_id"]) for item in response.json()["items"]]


async def test_eski_isi_olan_sohbet_listelenir_yenisi_listelenmez(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    workspace_id = uuid.uuid4()
    old = await _old_job(engine, workspace_id)
    # Yeni işin sohbeti chat'te henüz yazılmamış olabilir.
    await job_row(engine, workspace_id, conversation_id=uuid.uuid4())

    assert await _listed(chat) == [(str(old), str(workspace_id))]


async def test_yalnizca_yuklenen_gorseli_olan_sohbet_de_listelenir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    # Gönderilmeyen yüklemenin sohbeti yoktur, 24 saat sonra kendisi silinir.
    workspace_id, conversation_id = uuid.uuid4(), uuid.uuid4()
    age = datetime.now(UTC) - datetime(2026, 12, 19, tzinfo=UTC)
    await upload_row(engine, workspace_id, conversation_id=conversation_id, age=age)
    await upload_row(engine, workspace_id, age=age)

    assert await _listed(chat) == [(str(conversation_id), str(workspace_id))]


async def test_silinen_sohbet_ve_silinen_hesap_listelenmez(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    kept_workspace, closed_workspace = uuid.uuid4(), uuid.uuid4()
    kept = await _old_job(engine, kept_workspace)
    purged = await _old_job(engine, kept_workspace)
    await _old_job(engine, closed_workspace)
    async with engine.begin() as connection:
        await connection.execute(
            insert(deleted_conversations).values(
                conversation_id=purged, workspace_id=kept_workspace
            )
        )
        await connection.execute(
            insert(deleted_accounts).values(workspace_id=closed_workspace, user_id=uuid.uuid4())
        )

    assert await _listed(chat) == [(str(kept), str(kept_workspace))]


async def test_sohbetler_sayfa_sayfa_doner(chat: AsyncClient, engine: AsyncEngine) -> None:
    workspace_id = uuid.uuid4()
    conversations = sorted([str(await _old_job(engine, workspace_id)) for _ in range(3)])

    first = await chat.get(CONVERSATIONS, params={"created_before": DAY_AGO, "limit": 2})
    cursor = first.json()["next_cursor"]
    rest = await _listed(chat, limit=2, cursor=cursor)

    assert [item["conversation_id"] for item in first.json()["items"]] == conversations[:2]
    assert [conversation for conversation, _ in rest] == conversations[2:]
    last = await chat.get(CONVERSATIONS, params={"created_before": DAY_AGO, "cursor": cursor})
    assert last.json()["next_cursor"] is None


async def test_bozuk_imlec_ve_saat_dilimsiz_tarih_reddedilir(chat: AsyncClient) -> None:
    bad_cursor = await chat.get(CONVERSATIONS, params={"created_before": DAY_AGO, "cursor": "x"})
    naive = await chat.get(CONVERSATIONS, params={"created_before": "2026-12-20T12:00:00"})

    assert _problem(bad_cursor) == (422, "validation_failed")
    assert _problem(naive) == (422, "validation_failed")


async def test_sohbet_listesini_yalnizca_chat_okur(connect: Connect) -> None:
    async with connect({"azp": "billing"}) as billing:
        response = await billing.get(CONVERSATIONS, params={"created_before": DAY_AGO})

    assert _problem(response) == (403, "forbidden")
