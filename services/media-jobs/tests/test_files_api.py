"""uploadFile ve getFileContent: dosyanın yüklenmesi ve kendisi.

Gerçek uygulama, PostgreSQL ve dosya deposuyla.
"""

import base64
import io
import json
import logging
import os
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from codit_platform.db import create_engine
from httpx2 import ASGITransport, AsyncClient, Response
from image_samples import SECRET, jpeg, png, segment
from media_rows import file_row, job_row, upload_row
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.file_cipher import AesFileCipher
from media_jobs_service.adapters.tables import (
    deleted_accounts,
    media_files,
    metadata,
    upload_settings,
)
from media_jobs_service.config import MediaJobsApiSettings
from media_jobs_service.main import create_app

pytestmark = pytest.mark.anyio

UPLOAD_SETTINGS = "/v1/admin/media-jobs/upload-settings"

# Kök conftest.py'deki Storage. mypy bu servisi ayrı incelediği için o tip buradan görünmüyor.
Storage = Any
MASTER_KEYS = f"mk1={base64.b64encode(os.urandom(32)).decode()}"
WORKSPACE = uuid.uuid4()
# Küçük ama gerçek bir PNG'nin başı. Tür satırdan gelir, içerik yalnızca geri dönmeli.
PNG = b"\x89PNG\r\n\x1a\n" + os.urandom(2000)


class _FakeVerifier:
    def __init__(self, claims: dict[str, Any]) -> None:
        self.claims = claims
        self.verified = 0

    async def verify(self, token: str) -> dict[str, Any]:
        self.verified += 1
        return {"sub": "kc", **self.claims}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
        # Migration'ın yazdığı başlangıç ayarı.
        await connection.execute(insert(upload_settings).values(images_per_hour=60))
    yield engine
    await engine.dispose()


class _Services:
    """Keycloak ve model'in denetim ucu. Varsayılan cevap "serbest" (#368)."""

    def __init__(self) -> None:
        self.decision: tuple[int, Any] = (
            200,
            {
                "is_allowed": True,
                "topic": None,
                "checked_topics": ["sexual", "violence", "self_harm"],
                "provider_version": "omni-moderation-latest",
            },
        )
        self.checks: list[dict[str, Any]] = []

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "keycloak":
            return httpx2.Response(200, json={"access_token": "svc", "expires_in": 300})
        assert request.url.path == "/internal/moderation-checks"
        self.checks.append(json.loads(request.content))
        status, body = self.decision
        if isinstance(body, BaseException):
            raise body
        return httpx2.Response(status, json=body)


@pytest.fixture
def services() -> _Services:
    return _Services()


@pytest.fixture
def keys(storage: Storage) -> Iterator[list[str]]:
    """Testin depoya yazdığı nesneler. Adları satırın kuralına uyduğu için önekleri yok."""
    written: list[str] = []
    yield written
    for key in written:
        storage.client.delete_object(Bucket=storage.bucket, Key=key)


def _settings(engine: AsyncEngine, storage: Storage, **changes: str) -> MediaJobsApiSettings:
    return MediaJobsApiSettings.model_validate(
        {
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
            "REQUIRED_CONSENTS": "terms:v1",
            "MEDIA_JOBS_MASTER_KEYS": MASTER_KEYS,
            "LITELLM_URL": "http://litellm",
            "LITELLM_MEDIA_JOBS_KEY": "sk-yok",
        }
        | changes
    )


type Connect = Callable[..., AbstractAsyncContextManager[AsyncClient]]


@pytest.fixture
def connect(engine: AsyncEngine, storage: Storage, services: _Services) -> Connect:
    @asynccontextmanager
    async def connect(
        claims: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        **settings: str,
    ) -> AsyncIterator[AsyncClient]:
        app = create_app(
            _settings(engine, storage, **settings), transport=httpx2.MockTransport(services)
        )
        app.state.token_verifier = _FakeVerifier(
            claims or {"uid": str(uuid.uuid4()), "wids": [str(WORKSPACE)], "roles": []}
        )
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app),
                base_url="http://media-jobs",
                headers={"Authorization": "Bearer t-1"} if headers is None else headers,
            ) as client,
        ):
            client.app = app  # type: ignore[attr-defined]
            yield client

    return connect


async def _stored(
    engine: AsyncEngine,
    storage: Storage,
    keys: list[str],
    content: bytes = PNG,
    *,
    workspace_id: uuid.UUID = WORKSPACE,
    content_type: str = "image/png",
) -> uuid.UUID:
    """Şifrelenip depoya yazılmış, satırı olan bir dosya."""
    file_id = uuid.uuid4()
    key = f"{workspace_id}/{file_id}"
    sealed = await AesFileCipher(SecretStr(MASTER_KEYS)).seal(file_id, content)
    storage.client.put_object(Bucket=storage.bucket, Key=key, Body=sealed.content)
    keys.append(key)
    async with engine.begin() as connection:
        await connection.execute(
            insert(media_files).values(
                id=file_id,
                workspace_id=workspace_id,
                origin="uploaded",
                object_key=key,
                content_type=content_type,
                size_bytes=len(content),
                width=1,
                height=1,
                key_encrypted=sealed.key_encrypted,
                master_key_id=sealed.master_key_id,
            )
        )
    return file_id


def _path(file_id: uuid.UUID, workspace_id: uuid.UUID = WORKSPACE) -> str:
    return f"/v1/workspaces/{workspace_id}/files/{file_id}/content"


async def test_dosya_sifresi_cozulmus_ve_guvenli_basliklarla_doner(
    engine: AsyncEngine, storage: Storage, keys: list[str], connect: Connect
) -> None:
    file_id = await _stored(engine, storage, keys)

    async with connect() as client:
        response = await client.get(_path(file_id))

    assert response.status_code == 200
    assert response.content == PNG
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "sandbox; default-src 'none'"
    assert response.headers["cache-control"] == "private, max-age=300"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    assert "content-disposition" not in response.headers


@pytest.mark.parametrize(
    ("content_type", "extension"), [("image/png", "png"), ("image/webp", "webp")]
)
async def test_indirme_isteginde_dosya_adi_gelir(
    engine: AsyncEngine,
    storage: Storage,
    keys: list[str],
    connect: Connect,
    content_type: str,
    extension: str,
) -> None:
    file_id = await _stored(engine, storage, keys, content_type=content_type)

    async with connect() as client:
        response = await client.get(_path(file_id), params={"download": "true"})

    assert response.headers["content-type"] == content_type
    assert (
        response.headers["content-disposition"] == f'attachment; filename="{file_id}.{extension}"'
    )


async def _generated(
    engine: AsyncEngine, storage: Storage, keys: list[str], content: bytes
) -> uuid.UUID:
    """Bir işin ürettiği, depoya yazılmış görsel."""
    file_id = await _stored(engine, storage, keys, content)
    conversation_id = uuid.uuid4()
    job_id = await job_row(engine, WORKSPACE, conversation_id=conversation_id)
    async with engine.begin() as connection:
        await connection.execute(
            update(media_files)
            .where(media_files.c.id == file_id)
            .values(origin="generated", job_id=job_id, conversation_id=conversation_id)
        )
    return file_id


def _real_png() -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (64, 64), (200, 0, 0)).save(output, "PNG")
    return output.getvalue()


async def test_uretilen_gorsel_istenen_boyutta_iner(
    engine: AsyncEngine, storage: Storage, keys: list[str], connect: Connect
) -> None:
    file_id = await _generated(engine, storage, keys, _real_png())

    async with connect() as client:
        response = await client.get(_path(file_id) + "?width=100&height=40&download=true")

    assert response.status_code == 200
    assert Image.open(io.BytesIO(response.content)).size == (100, 40)
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "private, max-age=300"
    assert response.headers["content-disposition"] == f'attachment; filename="{file_id}-100x40.png"'


async def test_yuklenen_ve_baska_alanin_gorseli_boyutlandirilmaz(
    engine: AsyncEngine, storage: Storage, keys: list[str], connect: Connect
) -> None:
    uploaded = await _stored(engine, storage, keys, _real_png())
    others = await _stored(engine, storage, keys, _real_png(), workspace_id=uuid.uuid4())

    async with connect() as client:
        for file_id in (uploaded, others):
            response = await client.get(_path(file_id) + "?width=100&height=40")
            assert (response.status_code, response.json()["code"]) == (404, "not_found")


async def test_acilamayan_gorsel_boyutlandirilamaz_ama_kendisi_iner(
    engine: AsyncEngine,
    storage: Storage,
    keys: list[str],
    connect: Connect,
    caplog: pytest.LogCaptureFixture,
) -> None:
    file_id = await _generated(engine, storage, keys, PNG)

    async with connect() as client:
        response = await client.get(_path(file_id) + "?width=100&height=40")
        original = await client.get(_path(file_id))

    assert (response.status_code, response.json()["code"]) == (422, "image_not_resizable")
    assert (original.status_code, original.content) == (200, PNG)
    record = next(r for r in caplog.records if r.message == "files.not_resizable")
    assert record.levelno == logging.ERROR


@pytest.mark.parametrize(
    ("query", "errors"),
    [
        ("width=100", [{"field": "height", "code": "required"}]),
        ("height=100", [{"field": "width", "code": "required"}]),
        ("width=15&height=100", [{"field": "width", "code": "invalid"}]),
        ("width=100&height=4097", [{"field": "height", "code": "invalid"}]),
    ],
)
async def test_sinir_disi_boyut_422_alir(
    connect: Connect, query: str, errors: list[dict[str, str]]
) -> None:
    async with connect() as client:
        response = await client.get(f"{_path(uuid.uuid4())}?{query}")

    assert (response.status_code, response.json()["errors"]) == (422, errors)


async def test_baska_calisma_alaninin_dosyasi_bulunmaz(
    engine: AsyncEngine, storage: Storage, keys: list[str], connect: Connect
) -> None:
    other = uuid.uuid4()
    file_id = await _stored(engine, storage, keys, workspace_id=other)

    async with connect() as client:
        # Kullanıcı o alanın üyesi değil.
        not_member = await client.get(_path(file_id, other))
        # Kullanıcının kendi alanının adresiyle başka alanın dosyası.
        wrong_place = await client.get(_path(file_id))

    for response in (not_member, wrong_place):
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


async def test_silinen_dosya_bulunmaz(
    engine: AsyncEngine, storage: Storage, keys: list[str], connect: Connect
) -> None:
    file_id = await _stored(engine, storage, keys)
    async with engine.begin() as connection:
        await connection.execute(
            update(media_files)
            .where(media_files.c.id == file_id)
            .values(deleted_at=media_files.c.created_at, key_encrypted=None, master_key_id=None)
        )

    async with connect() as client:
        response = await client.get(_path(file_id))

    assert response.status_code == 404


async def test_misafir_oturumu_tokena_bakilmadan_404_alir(
    engine: AsyncEngine, storage: Storage, keys: list[str], connect: Connect
) -> None:
    file_id = await _stored(engine, storage, keys)

    async with connect(headers={"X-Trial-Token": "misafir"}) as client:
        guest = await client.get(_path(file_id))
        verified = client.app.state.token_verifier.verified  # type: ignore[attr-defined]
    async with connect(headers={}) as client:
        anonymous = await client.get(_path(file_id))

    assert (guest.status_code, guest.json()["code"]) == (404, "not_found")
    assert verified == 0
    assert anonymous.status_code == 401


@pytest.mark.parametrize("damage", ["missing", "short", "tampered"])
async def test_okunamayan_dosya_404_doner_ve_hata_log_u_yazar(
    engine: AsyncEngine,
    storage: Storage,
    keys: list[str],
    connect: Connect,
    damage: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    file_id = await _stored(engine, storage, keys)
    key = f"{WORKSPACE}/{file_id}"
    if damage == "missing":
        storage.client.delete_object(Bucket=storage.bucket, Key=key)
    else:
        body = storage.client.get_object(Bucket=storage.bucket, Key=key)["Body"].read()
        changed = body[:-1] if damage == "short" else body[:-1] + bytes([body[-1] ^ 1])
        storage.client.put_object(Bucket=storage.bucket, Key=key, Body=changed)

    async with connect() as client:
        response = await client.get(_path(file_id))

    assert response.status_code == 404
    record = next(r for r in caplog.records if r.message == "files.unreadable")
    assert record.levelno == logging.ERROR
    assert record.file_id == str(file_id)  # type: ignore[attr-defined]


async def test_ana_anahtar_ayarda_yoksa_503_doner(
    engine: AsyncEngine,
    storage: Storage,
    keys: list[str],
    connect: Connect,
    caplog: pytest.LogCaptureFixture,
) -> None:
    file_id = await _stored(engine, storage, keys)
    other = f"mk2={base64.b64encode(os.urandom(32)).decode()}"

    async with connect(MEDIA_JOBS_MASTER_KEYS=other) as client:
        response = await client.get(_path(file_id))

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")
    record = next(r for r in caplog.records if r.message == "files.master_key_missing")
    assert record.levelno == logging.ERROR
    assert record.master_key_id == "mk1"  # type: ignore[attr-defined]


async def test_depoya_ulasilamazsa_503_doner(
    engine: AsyncEngine, storage: Storage, keys: list[str], connect: Connect
) -> None:
    file_id = await _stored(engine, storage, keys)

    async with connect(MEDIA_JOBS_STORAGE_ENDPOINT="http://127.0.0.1:9") as client:
        response = await client.get(_path(file_id))

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


UPLOADS = f"/v1/workspaces/{WORKSPACE}/files"
MEMBER = {
    "uid": str(uuid.uuid4()),
    "wids": [str(WORKSPACE)],
    "roles": [],
    "consents": ["terms:v1"],
}


async def _upload(
    client: AsyncClient, keys: list[str], content: bytes, path: str = UPLOADS
) -> Response:
    # Tür başlıktan değil dosyadan bulunur, bu yüzden hep aynı başlık gider.
    response = await client.post(path, content=content, headers={"Content-Type": "image/png"})
    if response.status_code == 201:
        keys.append(f"{WORKSPACE}/{response.json()['file_id']}")
    return response


async def _count(engine: AsyncEngine) -> int:
    async with engine.connect() as connection:
        return (
            await connection.execute(select(func.count()).select_from(media_files))
        ).scalar_one()


async def test_yuklenen_gorsel_gizli_bilgisi_olmadan_geri_okunur(
    keys: list[str], connect: Connect
) -> None:
    photo = jpeg(640, 480, segment(0xE1, b"Exif\x00\x00" + SECRET))

    async with connect(MEMBER) as client:
        uploaded = await _upload(client, keys, photo)
        stored = await client.get(_path(uuid.UUID(uploaded.json()["file_id"])))

    assert uploaded.status_code == 201
    assert (uploaded.json()["width"], uploaded.json()["height"]) == (640, 480)
    assert stored.content == jpeg(640, 480)
    assert stored.headers["content-type"] == "image/jpeg"


@pytest.mark.parametrize(
    ("content", "status", "code"),
    [
        (b"%PDF-1.7", 415, "unsupported_file_type"),
        (png()[:-4], 422, "unreadable_image"),
        (png(4097, 1), 422, "image_too_large"),
        (png() + b"\x00" * 5 * 1024 * 1024, 413, "file_too_large"),
        (b"", 415, "unsupported_file_type"),
    ],
    ids=["pdf", "yarım", "geniş", "ağır", "boş"],
)
async def test_kabul_edilmeyen_dosya_kaydedilmez(
    engine: AsyncEngine,
    keys: list[str],
    connect: Connect,
    content: bytes,
    status: int,
    code: str,
) -> None:
    async with connect(MEMBER) as client:
        response = await _upload(client, keys, content)

    assert (response.status_code, response.json()["code"]) == (status, code)
    assert await _count(engine) == 0


@pytest.mark.parametrize(
    ("claims", "status", "code"),
    [
        (MEMBER | {"wids": [str(uuid.uuid4())]}, 404, "not_found"),
        (MEMBER | {"consents": []}, 403, "consent_required"),
    ],
    ids=["başkasının alanı", "onay yok"],
)
async def test_yukleme_yetkisi_olmayan_reddedilir(
    keys: list[str], connect: Connect, claims: dict[str, Any], status: int, code: str
) -> None:
    async with connect(claims) as client:
        response = await _upload(client, keys, png())

    assert (response.status_code, response.json()["code"]) == (status, code)


async def test_silinen_hesap_gorsel_yukleyemez(
    engine: AsyncEngine, keys: list[str], connect: Connect
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            insert(deleted_accounts).values(workspace_id=WORKSPACE, user_id=uuid.uuid4())
        )

    async with connect(MEMBER) as client:
        response = await _upload(client, keys, png())

    assert response.status_code == 404


async def test_bir_saatte_en_fazla_60_gorsel_yuklenir(
    engine: AsyncEngine, keys: list[str], connect: Connect
) -> None:
    await upload_row(engine, WORKSPACE, age=timedelta(minutes=61))
    for _ in range(59):
        await upload_row(engine, WORKSPACE)

    async with connect(MEMBER) as client:
        last = await _upload(client, keys, png())
        over = await _upload(client, keys, png())

    assert last.status_code == 201
    assert (over.status_code, over.json()["code"]) == (429, "too_many_uploads")


async def _changes(client: AsyncClient) -> list[dict[str, Any]]:
    params = {"topic": "settings"}
    response = await client.get("/v1/admin/media-jobs/audit-logs", params=params)
    items: list[dict[str, Any]] = response.json()["items"]
    return items


async def test_yonetici_saatlik_siniri_degistirir_ve_islem_gecmisine_yazilir(
    engine: AsyncEngine, keys: list[str], connect: Connect
) -> None:
    for _ in range(5):
        await upload_row(engine, WORKSPACE)
    admin = MEMBER | {"roles": ["admin"], "acr": "mfa"}

    async with connect(admin) as client:
        assert (await client.get(UPLOAD_SETTINGS)).json() == {"images_per_hour": 60}
        for _ in range(2):
            changed = await client.put(UPLOAD_SETTINGS, json={"images_per_hour": 5})
        over = await _upload(client, keys, png())
        logs = await _changes(client)

    assert (changed.status_code, changed.json()) == (200, {"images_per_hour": 5})
    assert (over.status_code, over.json()["code"]) == (429, "too_many_uploads")
    # Aynı değer ikinci kez yazılınca kayıt oluşmaz.
    [log] = logs
    assert (log["action"], log["actor_user_id"]) == ("upload_settings.updated", MEMBER["uid"])
    assert (log["before"], log["after"]) == ({"images_per_hour": 60}, {"images_per_hour": 5})


@pytest.mark.parametrize("value", [4, 301, "60", None])
async def test_aralik_disindaki_saatlik_sinir_kaydedilmez(connect: Connect, value: object) -> None:
    async with connect(MEMBER | {"roles": ["admin"], "acr": "mfa"}) as client:
        refused = await client.put(UPLOAD_SETTINGS, json={"images_per_hour": value})
        settings = (await client.get(UPLOAD_SETTINGS)).json()

    assert refused.status_code == 422
    assert settings == {"images_per_hour": 60}


async def test_uye_saatlik_siniri_goremez_ve_degistiremez(connect: Connect) -> None:
    async with connect(MEMBER) as client:
        assert (await client.get(UPLOAD_SETTINGS)).status_code == 403
        changed = await client.put(UPLOAD_SETTINGS, json={"images_per_hour": 5})

    assert changed.status_code == 403


# Yüklenen görselin içerik denetimi (#368). model'in denetim ucu sahtedir (_Services).

BLOCKED = {
    "is_allowed": False,
    "topic": "violence",
    "checked_topics": ["sexual", "violence", "self_harm"],
    "provider_version": "omni-moderation-latest",
}
# model denetim servisine ulaşamayınca böyle cevap veriyor: konu boş, sürüm none.
OUTAGE: dict[str, Any] = {
    "is_allowed": False,
    "topic": None,
    "checked_topics": [],
    "provider_version": "none",
}
# Yönetici görsel kanalındaki bütün konuları kapatırsa model hiç çağrı yapmadan böyle diyor.
NO_TOPICS: dict[str, Any] = {
    "is_allowed": True,
    "topic": None,
    "checked_topics": [],
    "provider_version": "none",
}


@pytest.mark.parametrize(
    ("topic", "code"),
    [("violence", "content_blocked"), ("self_harm", "content_blocked_self_harm")],
)
async def test_denetimden_gecmeyen_gorsel_kaydedilmez(
    engine: AsyncEngine,
    keys: list[str],
    connect: Connect,
    services: _Services,
    storage: Storage,
    topic: str,
    code: str,
) -> None:
    services.decision = (200, BLOCKED | {"topic": topic})

    async with connect(MEMBER) as client:
        response = await _upload(client, keys, png())

    assert (response.status_code, response.json()["code"]) == (422, code)
    assert await _count(engine) == 0
    # Depoya da yazılmamış olmalı: denetim şifrelemeden önce çalışıyor.
    listed = storage.client.list_objects_v2(Bucket=storage.bucket, Prefix=f"{WORKSPACE}/")
    assert listed.get("Contents", []) == []


@pytest.mark.parametrize(
    "decision",
    [
        (200, OUTAGE),
        (500, {"code": "internal"}),
        (200, {"is_allowed": "evet"}),
        (0, httpx2.ConnectError("model kapalı")),
    ],
    ids=["kesinti", "hata", "bozuk gövde", "bağlantı yok"],
)
async def test_denetlenemeyen_gorsel_reddedilir(
    engine: AsyncEngine,
    keys: list[str],
    connect: Connect,
    services: _Services,
    decision: tuple[int, Any],
) -> None:
    """Metinde kesinti isteği geçiriyor, yüklenen görselde geçirmiyor (#368)."""
    services.decision = decision

    async with connect(MEMBER) as client:
        response = await _upload(client, keys, png())

    assert (response.status_code, response.json()["code"]) == (503, "moderation_unavailable")
    assert await _count(engine) == 0


async def test_denetlenecek_konu_kalmayan_gorsel_gecer(
    keys: list[str], connect: Connect, services: _Services
) -> None:
    """Boş checked_topics burada kesinti demek değil: yönetici konuları kapatmış olabilir."""
    services.decision = (200, NO_TOPICS)

    async with connect(MEMBER) as client:
        response = await _upload(client, keys, png())

    assert response.status_code == 201


async def test_denetime_temizlenmis_gorsel_gider(
    keys: list[str], connect: Connect, services: _Services
) -> None:
    """Kullanıcının dosyasındaki EXIF denetime gitmiyor, sağlayıcı yalnızca pikselleri görüyor."""
    photo = jpeg(640, 480, segment(0xE1, b"Exif\x00\x00" + SECRET))

    async with connect(MEMBER) as client:
        uploaded = await _upload(client, keys, photo)

    assert uploaded.status_code == 201
    sent = services.checks[0]
    assert sent["channel"] == "image_input"
    assert sent["text"] is None
    assert sent["images"][0]["content_type"] == "image/jpeg"
    data = base64.b64decode(sent["images"][0]["data"])
    assert data == jpeg(640, 480)
    assert SECRET not in data


@pytest.mark.parametrize(
    ("content", "rows"),
    [(b"%PDF-1.7", 0), (png(), 60)],
    ids=["kabul edilmeyen dosya", "saatlik sınır"],
)
async def test_reddedilen_istek_denetime_gitmez(
    engine: AsyncEngine,
    keys: list[str],
    connect: Connect,
    services: _Services,
    content: bytes,
    rows: int,
) -> None:
    """Denetim sınırdan sonra: sınırı aşan biri sınırsız sağlayıcı çağrısı yaptıramaz."""
    for _ in range(rows):
        await upload_row(engine, WORKSPACE)

    async with connect(MEMBER) as client:
        response = await _upload(client, keys, content)

    assert response.status_code in (415, 429)
    assert services.checks == []


# checkFiles ve readFileForAnswer: chat'in, mesaja eklenen görseller için çağırdığı uçlar.

CHAT = {"azp": "chat"}


async def _check(client: AsyncClient, *file_ids: uuid.UUID) -> Response:
    body = {"workspace_id": str(WORKSPACE), "file_ids": [str(file_id) for file_id in file_ids]}
    return await client.post("/internal/files/check", json=body)


async def test_eklenebilen_gorseller_istenen_sirayla_doner(
    engine: AsyncEngine, connect: Connect
) -> None:
    first, second = await upload_row(engine, WORKSPACE), await upload_row(engine, WORKSPACE)

    async with connect(CHAT) as client:
        response = await _check(client, second, first)

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {"file_id": str(file_id), "width": 640, "height": 480} for file_id in (second, first)
        ]
    }


async def test_eklenemeyen_gorsel_donmez(engine: AsyncEngine, connect: Connect) -> None:
    foreign = await upload_row(engine, uuid.uuid4())
    sent = await upload_row(engine, WORKSPACE, conversation_id=uuid.uuid4())
    # Silinmesine 12 saatten az kaldı, bağlayan olay gecikirse kaybolabilir.
    old = await upload_row(engine, WORKSPACE, age=timedelta(hours=12, minutes=1))
    generated = await file_row(engine, await job_row(engine, WORKSPACE))
    deleted = await upload_row(engine, WORKSPACE)
    async with engine.begin() as connection:
        await connection.execute(
            update(media_files)
            .where(media_files.c.id == deleted)
            .values(deleted_at=func.now(), key_encrypted=None, master_key_id=None)
        )

    async with connect(CHAT) as client:
        response = await _check(client, foreign, sent, old, generated, deleted)
        too_many = await _check(client, *(uuid.uuid4() for _ in range(6)))

    assert response.json() == {"items": []}
    assert too_many.status_code == 422


async def test_chat_gorselin_baytlarini_okur(
    engine: AsyncEngine, storage: Storage, keys: list[str], connect: Connect
) -> None:
    file_id = await _stored(engine, storage, keys)

    async with connect(CHAT) as client:
        found = await client.get(f"/internal{_path(file_id).removeprefix('/v1')}")
        foreign = await client.get(f"/internal{_path(file_id, uuid.uuid4()).removeprefix('/v1')}")

    assert (found.status_code, found.content) == (200, PNG)
    assert found.headers["content-type"] == "image/png"
    assert (foreign.status_code, foreign.json()["code"]) == (404, "not_found")


async def test_ic_uclari_yalnizca_chat_cagirir(connect: Connect) -> None:
    async with connect({"azp": "billing"}) as client:
        checked = await _check(client, uuid.uuid4())
        read = await client.get(f"/internal{_path(uuid.uuid4()).removeprefix('/v1')}")

    assert checked.status_code == read.status_code == 403
