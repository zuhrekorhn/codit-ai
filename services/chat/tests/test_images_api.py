"""Görsel isteği uçları. Veritabanı gerçek, Keycloak ve media-jobs sahte."""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from chat_contract import assert_matches
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.tables import message_media_files, messages
from chat_service.config import ChatApiSettings
from chat_service.main import create_app

pytestmark = pytest.mark.anyio
WORKSPACE, MODEL, JOB = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
IMAGES = f"/v1/workspaces/{WORKSPACE}/conversations/images"
BODY = {
    "content": [{"type": "text", "text": "Kedi çiz"}],
    "image": {"aspect": "square", "quality": "low"},
}
CONSENTS = frozenset({"terms:v2", "privacy_notice:v1"})


def _job(message_id: str) -> dict[str, Any]:
    return {
        "id": str(JOB),
        "message_id": message_id,
        "conversation_id": str(uuid.uuid4()),
        "workspace_id": str(WORKSPACE),
        "model_id": str(MODEL),
        "kind": "image",
        "options": {"aspect": "square", "quality": "low"},
        "status": "reserved",
        "error_code": None,
        "estimated_cost": 4_100_000,
        "cost": None,
        "platform_cost": None,
        "file_ids": [],
        "created_at": "2026-12-21T12:00:00Z",
        "started_at": None,
        "finished_at": None,
    }


class MediaJobs:
    def __init__(self) -> None:
        self.create: tuple[int, dict[str, Any] | None] = (201, None)
        self.paths: list[str] = []
        self.prompts: list[str] = []
        # model'in görsel isteği kontrolüne verdiği cevap.
        self.drawing: str | None = None

    async def __call__(self, request: httpx2.Request) -> Response:
        if request.url.path == "/internal/completions/route":
            return Response(200, json={"drawing": self.drawing})
        if request.url.host != "media-jobs":
            return Response(200, json={"access_token": "servis-token", "expires_in": 300})
        self.paths.append(request.url.path)
        body = json.loads(request.content)
        if request.url.path == "/internal/jobs":
            status, problem = self.create
            return Response(status, json=problem or _job(body["message_id"]))
        if request.url.path == "/internal/jobs/start":
            self.prompts.append(body["prompt"])
            return Response(202, json=_job(body["message_id"]) | {"status": "running"})
        return Response(204)


@pytest.fixture
def media_jobs() -> MediaJobs:
    return MediaJobs()


@pytest.fixture
def app(settings: ChatApiSettings, media_jobs: MediaJobs) -> FastAPI:
    app = create_app(settings, transport=httpx2.MockTransport(media_jobs))
    app.dependency_overrides[current_user] = lambda: User(
        uuid.uuid4(), frozenset({WORKSPACE}), frozenset(), CONSENTS
    )
    return app


@pytest.fixture
async def client(app: FastAPI, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        yield client


def _headers(key: uuid.UUID | None = None) -> dict[str, str]:
    return {"Idempotency-Key": str(key or uuid.uuid4())}


async def test_gorsel_sohbeti_bekleyen_cevapla_acilir(
    client: AsyncClient, media_jobs: MediaJobs
) -> None:
    response = await client.post(IMAGES, json=BODY, headers=_headers())

    assert response.status_code == 201
    message = response.json()
    assert_matches("Message", message)
    assert (message["role"], message["kind"], message["status"]) == (
        "assistant",
        "image",
        "pending",
    )
    assert (message["image"], message["files"], message["model_id"]) == (
        {"aspect": "square", "quality": "low"},
        [],
        str(MODEL),
    )
    assert media_jobs.paths == ["/internal/jobs", "/internal/jobs/start"]


async def test_yazilan_boyut_mesajda_doner(client: AsyncClient) -> None:
    body = BODY | {"content": [{"type": "text", "text": "1080x1920 piksel elma çiz"}]}

    message = (await client.post(IMAGES, json=body, headers=_headers())).json()

    assert_matches("Message", message)
    assert message["requested_size"] == {"width": 1080, "height": 1920}
    assert message["image"] == {"aspect": "portrait", "quality": "low"}


async def test_yapilamayan_boyut_is_acilmadan_422_alir(
    client: AsyncClient, media_jobs: MediaJobs
) -> None:
    body = BODY | {"content": [{"type": "text", "text": "10x5000 piksel çizgi"}]}

    response = await client.post(IMAGES, json=body, headers=_headers())

    assert (response.status_code, response.json()["code"]) == (422, "image_size_not_supported")
    assert media_jobs.paths == []


async def test_tekrar_gelen_istek_ayni_mesaji_200_ile_alir(
    client: AsyncClient, media_jobs: MediaJobs
) -> None:
    key = uuid.uuid4()
    first = await client.post(IMAGES, json=BODY, headers=_headers(key))

    again = await client.post(IMAGES, json=BODY, headers=_headers(key))

    assert (again.status_code, again.json()["id"]) == (200, first.json()["id"])
    assert media_jobs.paths.count("/internal/jobs") == 1


async def test_var_olan_sohbete_gorsel_gonderilir(client: AsyncClient) -> None:
    first = (await client.post(IMAGES, json=BODY, headers=_headers())).json()
    url = f"/v1/workspaces/{WORKSPACE}/conversations/{first['conversation_id']}/images"

    # İlk görsel hâlâ bekliyor.
    response = await client.post(url, json=BODY, headers=_headers())

    assert (response.status_code, response.json()["code"]) == (409, "answer_in_progress")
    assert response.json()["message_id"] == first["id"]


@pytest.mark.parametrize(
    ("status", "problem", "code"),
    [
        (
            402,
            {"code": "insufficient_credit", "available_cost": 0, "required_cost": 9},
            "insufficient_credit",
        ),
        (429, {"code": "daily_limit_reached", "available_cost": 0}, "daily_limit_reached"),
        (422, {"code": "model_not_available"}, "model_not_available"),
        (409, {"code": "job_cancelled"}, "idempotency_key_reused"),
        (503, {"code": "service_unavailable"}, "service_unavailable"),
    ],
)
async def test_media_jobs_retleri_sozlesmedeki_kodla_doner(
    client: AsyncClient,
    media_jobs: MediaJobs,
    status: int,
    problem: dict[str, Any],
    code: str,
) -> None:
    media_jobs.create = (status, problem)

    response = await client.post(IMAGES, json=BODY, headers=_headers())

    assert response.json()["code"] == code
    listed = await client.get(f"/v1/workspaces/{WORKSPACE}/conversations")
    assert listed.json()["items"] == []


@pytest.mark.parametrize(
    "body",
    [
        BODY | {"image": {"aspect": "panorama", "quality": "low"}},
        BODY | {"extra": 1},
        {"content": [{"type": "text", "text": "a" * 4001}], "image": BODY["image"]},
        {"content": [], "image": BODY["image"]},
        {"content": [{"type": "text", "text": "a\ud800b"}], "image": BODY["image"]},
    ],
)
async def test_gecersiz_istek_reddedilir(
    client: AsyncClient, media_jobs: MediaJobs, body: dict[str, Any]
) -> None:
    # json.dumps vekil karakteri \ud800 kaçışıyla yazar, istemci de onu kodlayabilir.
    headers = _headers() | {"Content-Type": "application/json"}
    response = await client.post(IMAGES, content=json.dumps(body), headers=headers)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert media_jobs.paths == []


async def test_gorsel_yeniden_olusturulunca_bekleyen_surum_201_ile_doner(
    client: AsyncClient, engine: AsyncEngine, media_jobs: MediaJobs
) -> None:
    first = (await client.post(IMAGES, json=BODY, headers=_headers())).json()
    async with engine.begin() as connection:
        await connection.execute(
            messages.update()
            .where(messages.c.role == "assistant")
            .values(status="completed", completed_at=messages.c.created_at)
        )
    url = f"/v1/workspaces/{WORKSPACE}/messages/{first['id']}/regenerate"
    key = uuid.uuid4()

    response = await client.post(url, headers=_headers(key))
    again = await client.post(url, headers=_headers(key))

    assert response.status_code == 201
    assert_matches("Message", response.json())
    assert (response.json()["variant"], response.json()["kind"], response.json()["status"]) == (
        2,
        "image",
        "pending",
    )
    assert (again.status_code, again.json()["id"]) == (200, response.json()["id"])
    assert media_jobs.paths.count("/internal/jobs") == 2


async def test_yaziyla_istenen_gorsel_bekleyen_mesaj_olarak_doner(
    client: AsyncClient, engine: AsyncEngine, media_jobs: MediaJobs
) -> None:
    media_jobs.drawing = "Kısa saçlı kız"
    conversations, key = f"/v1/workspaces/{WORKSPACE}/conversations", uuid.uuid4()
    body = {"content": BODY["content"], "web_search": False}

    first = await client.post(conversations, json=body, headers=_headers(key))
    again = await client.post(conversations, json=body, headers=_headers(key))

    assert first.status_code == 201
    message = first.json()
    assert_matches("Message", message)
    assert (message["kind"], message["status"], message["image"]) == (
        "image",
        "pending",
        {"aspect": "square", "quality": "medium"},
    )
    assert (again.status_code, again.json()["id"]) == (200, message["id"])
    assert media_jobs.paths.count("/internal/jobs") == 1

    async with engine.begin() as connection:
        await connection.execute(
            messages.update()
            .where(messages.c.role == "assistant")
            .values(status="completed", completed_at=messages.c.created_at)
        )
    url = f"{conversations}/{message['conversation_id']}"
    second = await client.post(
        f"{url}/messages", json={"content": BODY["content"]}, headers=_headers()
    )
    assert (second.status_code, second.json()["seq"]) == (201, 2)
    assert (await client.get(url)).json()["web_search"] is False
    # Tarif API'de dönmez, kullanıcının yazdığı döner.
    items = (await client.get(f"{url}/messages")).json()["items"]
    assert [item["content"] for item in items] == [None, BODY["content"]] * 2


async def test_yaziyla_istenen_gorselde_kredi_reddi_ayni_kodla_doner(
    client: AsyncClient, media_jobs: MediaJobs
) -> None:
    media_jobs.drawing = "Kısa saçlı kız"
    problem = {"code": "insufficient_credit", "available_cost": 0, "required_cost": 9}
    media_jobs.create = (402, problem)

    response = await client.post(
        f"/v1/workspaces/{WORKSPACE}/conversations",
        json={"content": BODY["content"]},
        headers=_headers(),
    )

    assert (response.status_code, response.json()["code"]) == (402, "insufficient_credit")


async def _finish(engine: AsyncEngine, message_id: str) -> uuid.UUID:
    """Görseli media.completed gelmiş gibi bitirir ve dosyasının kimliğini döner."""
    file_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            messages.update()
            .where(messages.c.id == uuid.UUID(message_id))
            .values(status="completed", completed_at=messages.c.created_at)
        )
        await connection.execute(
            message_media_files.insert().values(
                message_id=uuid.UUID(message_id), file_id=file_id, position=0
            )
        )
    return file_id


@pytest.mark.parametrize("path", ["images", "messages"])
async def test_yalnizca_boyut_istenince_gorsel_yeniden_cizilmez(
    client: AsyncClient, engine: AsyncEngine, media_jobs: MediaJobs, path: str
) -> None:
    first = (await client.post(IMAGES, json=BODY, headers=_headers())).json()
    file_id = await _finish(engine, first["id"])
    media_jobs.paths.clear()
    url = f"/v1/workspaces/{WORKSPACE}/conversations/{first['conversation_id']}/{path}"
    body: dict[str, Any] = {"content": [{"type": "text", "text": "bunu 500x500 yap"}]}
    if path == "images":
        body["image"] = {"aspect": "portrait", "quality": "medium"}
    key = uuid.uuid4()

    response = await client.post(url, json=body, headers=_headers(key))
    again = await client.post(url, json=body, headers=_headers(key))

    assert (response.status_code, again.status_code) == (201, 200)
    message = response.json()
    assert_matches("Message", message)
    assert again.json() == message
    assert (message["status"], message["is_resized"], message["files"]) == (
        "completed",
        True,
        [{"file_id": str(file_id)}],
    )
    # Görsel yeniden çizilmediği için kendi oranında kalır.
    assert (message["image"], message["requested_size"]) == (
        {"aspect": "square", "quality": "low"},
        {"width": 500, "height": 500},
    )
    assert media_jobs.paths == []


async def test_boyutu_degisen_gorsel_yeniden_olusturulunca_ilk_istek_cizilir(
    client: AsyncClient, engine: AsyncEngine, media_jobs: MediaJobs
) -> None:
    first = (await client.post(IMAGES, json=BODY, headers=_headers())).json()
    await _finish(engine, first["id"])
    url = f"/v1/workspaces/{WORKSPACE}/conversations/{first['conversation_id']}/messages"
    body = {"content": [{"type": "text", "text": "bunu 500x500 yap"}]}
    resized = (await client.post(url, json=body, headers=_headers())).json()

    again = await client.post(
        f"/v1/workspaces/{WORKSPACE}/messages/{resized['id']}/regenerate", headers=_headers()
    )

    assert (again.status_code, again.json()["status"]) == (201, "pending")
    assert media_jobs.prompts == ["Kedi çiz", "Kedi çiz"]


async def test_hazirlanamayan_boyutta_gorsel_yeniden_cizilmez(
    client: AsyncClient, engine: AsyncEngine, media_jobs: MediaJobs
) -> None:
    first = (await client.post(IMAGES, json=BODY, headers=_headers())).json()
    await _finish(engine, first["id"])
    media_jobs.paths.clear()
    url = f"/v1/workspaces/{WORKSPACE}/conversations/{first['conversation_id']}/messages"
    body = {"content": [{"type": "text", "text": "bunu 9000x9000 yap"}]}

    response = await client.post(url, json=body, headers=_headers())

    assert (response.status_code, response.json()["code"]) == (422, "image_size_not_supported")
    assert media_jobs.paths == []
