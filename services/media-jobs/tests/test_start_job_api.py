"""startJob: gerçek uygulama, PostgreSQL ve dosya deposuyla. Görseli sahte sağlayıcı üretir.
Keycloak, model ve billing sahtedir (httpx MockTransport).

Görsel istenip kaydedilir, sonra kullanıcının dosya ucundan şifresi çözülmüş olarak okunur.
Aynı işi aynı anda başlatan ya da kapatan istekler tek sonuç bırakır. İsteğin metni hiçbir
tabloda, log'da, izde, cevapta ya da başka servise giden istekte görünmez.
"""

import asyncio
import base64
import json
import logging
import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import httpx2
import pytest
from codit_platform.db import create_engine
from codit_platform.telemetry import configure_telemetry
from httpx2 import ASGITransport, AsyncClient
from media_fakes import FakeImageProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service import main
from media_jobs_service.adapters.sql_jobs import SqlJobs
from media_jobs_service.adapters.sql_stale_jobs import SqlStaleJobs
from media_jobs_service.adapters.tables import media_files, media_jobs, metadata, outbox
from media_jobs_service.config import MediaJobsApiSettings
from media_jobs_service.domain.job import JobRequest, PriceCopy
from media_jobs_service.ports.image_provider import (
    ImageProvider,
    ImageProviderError,
    ImageRequest,
    ImageResult,
)
from media_jobs_service.ports.jobs import Opened
from media_jobs_service.ports.media_costs import MediaCost

if TYPE_CHECKING:
    from conftest import SchemaErrors

pytestmark = pytest.mark.anyio

# Kök conftest.py'deki Storage. mypy bu servisi ayrı incelediği için o tip buradan görünmüyor.
Storage = Any
MODEL, WORKSPACE, USER = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
PROMPT = "deniz kenarında bir fener"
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
    "expected_output_tokens": 272,
    "measured": True,
    "estimated_input_tokens": 90,
    "typical_input_tokens": 90,
    "estimated_cost": 1_500_000,
    "typical_cost": 1_000_000,
}


class Services:
    """Keycloak, model ve billing. Cevaplar testte değiştirilir, gelen istekler saklanır."""

    def __init__(self) -> None:
        self.cost: tuple[int, Any] = (200, COST)
        self.estimates: list[dict[str, Any]] = []
        self.cancels: list[dict[str, Any]] = []
        self.bodies: list[bytes] = []
        # Model fiyatı sorulurken çalışır: yarış testleri başlatmayı tam bu noktada durdurur.
        self.during_estimate: Callable[[], Awaitable[object]] | None = None

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.bodies.append(request.content)
        if request.url.host == "keycloak":
            return httpx2.Response(200, json={"access_token": "svc", "expires_in": 300})
        body = json.loads(request.content)
        if request.url.path == "/internal/media/estimate":
            self.estimates.append(body)
            if self.during_estimate is not None:
                await self.during_estimate()
            return httpx2.Response(self.cost[0], json=self.cost[1])
        if request.url.path == "/internal/reservations/cancel":
            self.cancels.append(body)
            return httpx2.Response(204)
        assert request.url.path == "/internal/reservations"
        return httpx2.Response(200, json={"reservation_id": str(uuid.uuid4())})


class _FakeVerifier:
    """chat'in servis token'ı ya da kullanıcının oturumu, isteğin başlığına göre."""

    async def verify(self, token: str) -> dict[str, Any]:
        if token == "kullanici":
            return {"sub": "kc", "uid": str(USER), "wids": [str(WORKSPACE)], "roles": []}
        return {"sub": "kc", "azp": "chat"}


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


@pytest.fixture
def keys(storage: Storage) -> Iterator[None]:
    """Testlerin yazdığı nesneler çalışma alanının önekiyle silinir."""
    yield
    listed = storage.client.list_objects_v2(Bucket=storage.bucket, Prefix=f"{WORKSPACE}/")
    for item in listed.get("Contents", []):
        storage.client.delete_object(Bucket=storage.bucket, Key=item["Key"])


type Connect = Callable[..., AbstractAsyncContextManager[AsyncClient]]
# Testlerin varsayılan sağlayıcısı. Durumu yok, testler arasında paylaşılabilir.
FAKE_PROVIDER = FakeImageProvider()


@pytest.fixture
def connect(engine: AsyncEngine, storage: Storage, services: Services, keys: None) -> Connect:
    @asynccontextmanager
    async def connect(
        spans: InMemorySpanExporter | None = None,
        provider: ImageProvider | None = FAKE_PROVIDER,
        **settings: str,
    ) -> AsyncIterator[AsyncClient]:
        """provider=None: uygulama sağlayıcıyı ayarlardan kendisi kurar."""
        values = {
            "MEDIA_JOBS_DATABASE_URL": engine.url.render_as_string(hide_password=False),
            "KEYCLOAK_URL": "http://keycloak",
            "KEYCLOAK_ISSUER": "http://keycloak/realms/codit",
            "KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET": "sir",
            "MODEL_URL": "http://model",
            "BILLING_URL": "http://billing",
            "MEDIA_JOBS_STORAGE_ENDPOINT": storage.settings.endpoint,
            "MEDIA_JOBS_STORAGE_BUCKET": storage.bucket,
            "MEDIA_JOBS_STORAGE_ACCESS_KEY": storage.settings.access_key.get_secret_value(),
            "MEDIA_JOBS_STORAGE_SECRET_KEY": storage.settings.secret_key.get_secret_value(),
            "MEDIA_JOBS_MASTER_KEYS": f"mk1={base64.b64encode(os.urandom(32)).decode()}",
            "MEDIA_JOBS_IMAGE_PROVIDER": "fake",
        }
        validated = MediaJobsApiSettings.model_validate(values | settings)
        app = main.create_app(
            validated,
            transport=httpx2.MockTransport(services),
            provider=provider,
        )
        app.state.token_verifier = _FakeVerifier()
        if spans is not None:
            tracing = configure_telemetry(app, service="media-jobs", settings=validated)
            tracing.add_span_processor(SimpleSpanProcessor(spans))
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app),
                base_url="http://media-jobs",
                headers={"Authorization": "Bearer chat"},
            ) as client,
        ):
            client.app = app  # type: ignore[attr-defined]
            yield client

    return connect


async def _reserved(client: AsyncClient, prompt: str = PROMPT) -> dict[str, Any]:
    body = {
        "message_id": str(uuid.uuid4()),
        "conversation_id": str(uuid.uuid4()),
        "workspace_id": str(WORKSPACE),
        "user_id": str(USER),
        "model_id": None,
        "kind": "image",
        "options": {"aspect": "square", "quality": "low"},
        "prompt_bytes": len(prompt.encode()),
    }
    response = await client.post("/internal/jobs", json=body)
    assert response.status_code == 201, response.text
    job: dict[str, Any] = response.json()
    return job


async def _start(client: AsyncClient, job: dict[str, Any], prompt: str = PROMPT) -> Any:
    # ensure_ascii: tek başına vekil karakter JSON'da yalnızca kaçış dizisiyle gönderilebilir.
    body = json.dumps({"message_id": job["message_id"], "prompt": prompt})
    return await client.post(
        "/internal/jobs/start", content=body, headers={"Content-Type": "application/json"}
    )


async def _closed(engine: AsyncEngine, job: dict[str, Any]) -> Any:
    """İşin kapanmasını bekler: görsel arka planda üretilir."""
    statement = select(media_jobs).where(media_jobs.c.id == uuid.UUID(job["id"]))
    for _ in range(200):
        async with engine.connect() as connection:
            row = (await connection.execute(statement)).one()
        if row.status in ("completed", "failed"):
            return row
        await asyncio.sleep(0.02)
    raise AssertionError(f"iş kapanmadı: {row.status}")


async def _events(engine: AsyncEngine) -> list[Any]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(outbox))).all())


async def test_gorsel_uretilir_kaydedilir_ve_kullaniciya_sifresi_cozulmus_doner(
    connect: Connect, engine: AsyncEngine, event_schema_errors: "SchemaErrors"
) -> None:
    async with connect() as client:
        job = await _reserved(client)

        started = await _start(client, job)
        row = await _closed(engine, job)
        content = await client.get(
            f"/v1/workspaces/{WORKSPACE}/files/{row.file_id}/content",
            headers={"Authorization": "Bearer kullanici"},
        )

    assert started.status_code == 202
    assert started.json()["status"] == "running"
    # Sahte sağlayıcının 1024² low görseli: 34 metin token'ı, 272 görsel token'ı.
    assert (row.status, row.input_tokens, row.output_tokens) == ("completed", 34, 272)
    # 1M token'ı 5 $ ve 30 $: 34 x 500 + 272 x 3.000 mikro-cent.
    assert row.cost == 833_000
    [event] = [e for e in await _events(engine) if e.event_type == "media.completed"]
    assert event.payload["file_ids"] == [str(row.file_id)]
    assert event_schema_errors("media.completed", event.payload) == []
    async with engine.connect() as connection:
        [file] = (await connection.execute(select(media_files))).all()
    assert (file.id, file.content_type, file.width, file.height) == (
        row.file_id,
        "image/png",
        1024,
        1024,
    )
    assert content.status_code == 200
    assert content.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(content.content) == file.size_bytes


async def test_baslamis_is_ikinci_kez_baslatilmaz(connect: Connect, engine: AsyncEngine) -> None:
    async with connect(provider=FakeImageProvider("hang")) as client:
        job = await _reserved(client)
        first = await _start(client, job)

        second = await _start(client, job)

    assert (first.status_code, second.status_code) == (202, 200)
    assert second.json()["status"] == "running"
    # Kapanışta takılan görev kesildi.
    row = await _closed(engine, job)
    assert (row.status, row.error_code) == ("failed", "interrupted")


async def test_kapanmis_is_409_olmayan_is_404_alir(connect: Connect, engine: AsyncEngine) -> None:
    async with connect() as client:
        job = await _reserved(client)
        await _start(client, job)
        await _closed(engine, job)

        closed = await _start(client, job)
        missing = await _start(client, {"message_id": str(uuid.uuid4())})

    assert (closed.status_code, closed.json()["code"]) == (409, "job_closed")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")


@pytest.mark.parametrize(
    ("prompt", "code"),
    [
        ("   ", "empty"),
        (PROMPT + " ve gün batımı", "too_long"),
        ("a" * 4001, "too_long"),
        ("\ud800", "invalid"),
    ],
    ids=["bos", "bayt", "karakter", "vekil"],
)
async def test_kurala_uymayan_metin_422_alir_ve_is_reserved_kalir(
    prompt: str, code: str, connect: Connect, engine: AsyncEngine
) -> None:
    async with connect() as client:
        job = await _reserved(client)

        response = await _start(client, job, prompt)

    assert response.status_code == 422
    assert response.json()["errors"] == [{"field": "prompt", "code": code}]
    async with engine.connect() as connection:
        status = await connection.scalar(
            select(media_jobs.c.status).where(media_jobs.c.id == uuid.UUID(job["id"]))
        )
    assert status == "reserved"


async def test_model_pasiflestiyse_is_kapanir_ve_rezerv_iptal_edilir(
    connect: Connect, engine: AsyncEngine, services: Services
) -> None:
    async with connect() as client:
        job = await _reserved(client)
        services.cost = (422, {"code": "model_not_available", "status": 422})

        response = await _start(client, job)

    assert (response.status_code, response.json()["code"]) == (409, "job_closed")
    row = await _closed(engine, job)
    assert (row.status, row.error_code, row.cost, row.platform_cost) == (
        "failed",
        "not_started",
        0,
        0,
    )
    assert services.cancels == [{"source": "media", "ref_id": job["id"]}]
    [event] = await _events(engine)
    assert event.payload["error_code"] == "not_started"


async def test_surecte_yer_yoksa_503_doner_ve_is_reserved_kalir(
    connect: Connect, engine: AsyncEngine
) -> None:
    async with connect(provider=FakeImageProvider("hang"), MEDIA_JOBS_MAX_RUNNING="1") as client:
        first, second = await _reserved(client), await _reserved(client)
        assert (await _start(client, first)).status_code == 202

        busy = await _start(client, second)

        assert (busy.status_code, busy.json()["code"]) == (503, "service_unavailable")
    async with engine.connect() as connection:
        status = await connection.scalar(
            select(media_jobs.c.status).where(media_jobs.c.id == uuid.UUID(second["id"]))
        )
    assert status == "reserved"


async def test_sahte_saglayici_acilista_uyari_yazar(
    connect: Connect, caplog: pytest.LogCaptureFixture
) -> None:
    async with connect(provider=None, MEDIA_JOBS_FAKE_IMAGE_BEHAVIOR="reject"):
        pass

    record = next(r for r in caplog.records if r.message == "media.fake_provider_enabled")
    assert (record.levelno, record.behavior) == (logging.WARNING, "reject")  # type: ignore[attr-defined]


async def test_rezervi_gelmemis_is_503_alir(connect: Connect, engine: AsyncEngine) -> None:
    # createJob billing'in cevabını bekliyor.
    price = PriceCopy(
        "token", 500_000_000, 3_000_000_000, None, None, 272, 90, 1_500_000, 1_000_000
    )
    request = JobRequest(
        uuid.uuid4(), uuid.uuid4(), WORKSPACE, USER, None, "image", COST["options"], 40
    )
    cost = MediaCost(MODEL, "gorsel-model", "1024x1024", 1024, 1024, price)
    opened = await SqlJobs(engine).open_reserving(request, cost, 300)
    assert isinstance(opened, Opened)

    async with connect() as client:
        response = await _start(client, {"message_id": str(request.message_id)})

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


def _slow() -> FakeImageProvider:
    """Görsel 0,3 saniyede üretilir: geç kalan istek işi running bulur."""
    return FakeImageProvider(delay=0.3)


async def _count(engine: AsyncEngine, table: Any) -> int:
    async with engine.connect() as connection:
        return len((await connection.execute(select(table))).all())


async def test_ayni_anda_gelen_iki_baslatma_tek_gorsel_uretir(
    connect: Connect, engine: AsyncEngine, services: Services
) -> None:
    async with connect(provider=_slow()) as client:
        job = await _reserved(client)
        # İkisi de işi reserved görüp modeli sorduktan sonra running yapmaya çalışır.
        services.during_estimate = asyncio.Barrier(2).wait

        responses = await asyncio.gather(_start(client, job), _start(client, job))
        row = await _closed(engine, job)

    assert sorted(r.status_code for r in responses) == [200, 202]
    assert {r.json()["status"] for r in responses} == {"running"}
    assert row.status == "completed"
    assert [e.event_type for e in await _events(engine)] == ["media.completed"]
    assert await _count(engine, media_files) == 1


async def _cancel(client: AsyncClient, job: dict[str, Any]) -> int:
    response = await client.post("/internal/jobs/cancel", json={"message_id": job["message_id"]})
    return response.status_code


async def _sweep(engine: AsyncEngine) -> list[uuid.UUID]:
    return await SqlStaleJobs(engine).close_unstarted(older_than=timedelta(0), limit=10)


@pytest.mark.parametrize("closer", ["cancel", "sweeper"])
async def test_baslatma_surerken_kapanan_is_baslamaz(
    closer: str, connect: Connect, engine: AsyncEngine, services: Services
) -> None:
    # Tek yer: başlamayan iş yerini bırakmazsa sonraki iş 503 alırdı.
    async with connect(MEDIA_JOBS_MAX_RUNNING="1") as client:
        job = await _reserved(client)
        closed: list[object] = []

        async def close() -> None:
            # startJob işi reserved gördü, modeli soruyor. Bu sırada iş kapanır.
            closed.append(await (_cancel(client, job) if closer == "cancel" else _sweep(engine)))

        services.during_estimate = close

        response = await _start(client, job)
        row = await _closed(engine, job)
        events, files = await _events(engine), await _count(engine, media_files)
        services.during_estimate = None
        later = await _start(client, await _reserved(client))

    assert closed == ([204] if closer == "cancel" else [[uuid.UUID(job["id"])]])
    assert (response.status_code, response.json()["code"]) == (409, "job_closed")
    assert (row.status, row.error_code, row.started_at) == ("failed", "not_started", None)
    [event] = events
    assert (event.event_type, event.payload["error_code"]) == ("media.failed", "not_started")
    assert files == 0
    # Rezervi kapatan taraf iptal eder. startJob ikinci kez göndermez.
    assert len(services.cancels) == (1 if closer == "cancel" else 0)
    assert later.status_code == 202


async def test_baslamis_is_iptal_edilemez_ve_suruculer_dokunmaz(
    connect: Connect, engine: AsyncEngine
) -> None:
    async with connect(provider=_slow()) as client:
        job = await _reserved(client)
        assert (await _start(client, job)).status_code == 202

        cancelled = await _cancel(client, job)
        swept = await _sweep(engine)
        row = await _closed(engine, job)

    assert (cancelled, swept) == (409, [])
    assert row.status == "completed"
    assert [e.event_type for e in await _events(engine)] == ["media.completed"]


# İsteğin metninde bu iz aranır. Hiçbir yerde çıkmamalı.
SECRET = "gizli-fener-5c1e"


class _LeakyProvider:
    """Kurala uymayan sağlayıcı: hata mesajına isteğin metnini koyar."""

    def __init__(self, error: type[Exception]) -> None:
        self._error = error

    async def generate(self, request: ImageRequest) -> ImageResult:
        raise self._error(f"sağlayıcı şunu çizemedi: {request.prompt}")


async def _leaks(
    engine: AsyncEngine,
    services: Services,
    responses: list[Any],
    caplog: pytest.LogCaptureFixture,
    spans: InMemorySpanExporter,
) -> list[str]:
    found = []
    async with engine.connect() as connection:
        for table in metadata.sorted_tables:
            rows = (await connection.execute(select(table))).all()
            found += [f"tablo {table.name}" for row in rows if SECRET in repr(row)]
    found += [
        f"log {r.msg}"
        for r in caplog.records
        if SECRET in r.getMessage() or SECRET in repr(vars(r))
    ]
    found += ["başka servise istek" for body in services.bodies if SECRET.encode() in body]
    found += [f"cevap {r.status_code}" for r in responses if SECRET in r.text]
    found += [f"iz {s.name}" for s in spans.get_finished_spans() if SECRET in s.to_json()]
    return found


@pytest.mark.parametrize(
    ("error", "status", "error_code"),
    [
        (None, "completed", None),
        (ImageProviderError, "failed", "provider_error"),
        (RuntimeError, "failed", "interrupted"),
    ],
    ids=["basari", "saglayici_hatasi", "beklenmeyen_hata"],
)
async def test_istegin_metni_uretimde_hicbir_yere_yazilmaz(
    error: type[Exception] | None,
    status: str,
    error_code: str | None,
    connect: Connect,
    engine: AsyncEngine,
    services: Services,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.DEBUG)
    spans = InMemorySpanExporter()
    prompt = f"{SECRET} deniz kenarında"

    provider = None if error is None else _LeakyProvider(error)
    async with connect(spans, provider) as client:
        job = await _reserved(client, prompt)
        started = await _start(client, job, prompt)
        row = await _closed(engine, job)
        read = await client.get(f"/internal/jobs/by-message/{job['message_id']}")

    assert started.status_code == 202
    assert (row.status, row.error_code) == (status, error_code)
    assert await _leaks(engine, services, [started, read], caplog, spans) == []
    # Tarama gerçekten izleri ve log'ları görüyor.
    assert any(s.name.startswith("POST /internal/jobs/start") for s in spans.get_finished_spans())
    assert any(r.msg == "media.started" for r in caplog.records)


@pytest.mark.parametrize(
    "prompt", [SECRET + "a" * 4000, "\ud800" + SECRET], ids=["karakter", "vekil"]
)
async def test_reddedilen_metin_cevapta_ve_loglarda_gorunmez(
    prompt: str,
    connect: Connect,
    engine: AsyncEngine,
    services: Services,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    spans = InMemorySpanExporter()

    async with connect(spans) as client:
        job = await _reserved(client)
        response = await _start(client, job, prompt)

    assert response.status_code == 422
    assert await _leaks(engine, services, [response], caplog, spans) == []
