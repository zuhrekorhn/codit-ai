"""Tabloların kuralları (CHECK, UNIQUE, FK) gerçek PostgreSQL'de.

Durum alanlarının birlikte tutarlı olması kodda değil veritabanında da korunur. Yanlış bir UPDATE
bile "bitti" görünen ama rezervi olmayan bir iş yazamaz.
"""

import itertools
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from codit_platform.db import create_engine
from sqlalchemy import delete, insert, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.tables import (
    job_cancellations,
    media_files,
    media_jobs,
    metadata,
)
from media_jobs_service.domain.image_file import MAX_FILE_BYTES

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")
ERROR_CODES = ["provider_error", "timeout", "rejected", "interrupted", "not_started", "save_failed"]
STATUSES = ["reserving", "reserved", "running", "completed", "failed"]


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


def _job(**changes: Any) -> dict[str, Any]:
    """Tamamlanmış, kurallara uyan bir iş. Testler yalnızca değiştirdiği alanı yazar."""
    job: dict[str, Any] = {
        "id": uuid.uuid4(),
        "message_id": uuid.uuid4(),
        "conversation_id": uuid.uuid4(),
        "workspace_id": WORKSPACE,
        "user_id": uuid.uuid4(),
        "model_id": uuid.uuid4(),
        "kind": "image",
        "gateway_model_name": "gpt-image",
        "options": {"aspect": "square", "quality": "medium"},
        "size": "1024x1024",
        "width": 1024,
        "height": 1024,
        "prompt_bytes": 14,
        "status": "completed",
        "reservation_id": uuid.uuid4(),
        "max_duration_seconds": 300,
        "pricing": "token",
        "input_per_mtok": 500_000_000,
        "output_per_mtok": 3_000_000_000,
        "expected_output_tokens": 1056,
        "typical_input_tokens": 64,
        "file_id": uuid.uuid4(),
        "estimated_cost": 3_300_000,
        "typical_cost": 3_200_000,
        "input_tokens": 64,
        "output_tokens": 1056,
        "cost": 3_200_000,
        "platform_cost": 0,
        "started_at": NOW,
        "finished_at": NOW,
    }
    return job | changes


def _file(job: dict[str, Any], **changes: Any) -> dict[str, Any]:
    file_id = changes.pop("id", job["file_id"])
    file: dict[str, Any] = {
        "id": file_id,
        "job_id": job["id"],
        "workspace_id": job["workspace_id"],
        "conversation_id": job["conversation_id"],
        "origin": "generated",
        "object_key": f"{job['workspace_id']}/{file_id}",
        "content_type": "image/png",
        "size_bytes": 1000,
        "width": 1024,
        "height": 1024,
        "key_encrypted": b"k" * 61,
        "master_key_id": "mk1",
    }
    return file | changes


async def _accepts(engine: AsyncEngine, table: Any, row: dict[str, Any]) -> bool:
    try:
        async with engine.begin() as connection:
            await connection.execute(insert(table).values(row))
    except IntegrityError:
        return False
    return True


async def _rejected_by(engine: AsyncEngine, table: Any, row: dict[str, Any]) -> str:
    with pytest.raises(IntegrityError) as error:
        async with engine.begin() as connection:
            await connection.execute(insert(table).values(row))
    return str(error.value.orig)


def _combination(
    status: str, error_code: str | None, started: bool, reserved: bool
) -> dict[str, Any]:
    """Durum alanlarının bir birleşimi. Diğer alanlar o duruma uygun doldurulur."""
    closed = status in ("completed", "failed")
    free = error_code == "not_started"
    return _job(
        status=status,
        error_code=error_code,
        started_at=NOW if started else None,
        file_id=uuid.uuid4() if started else None,
        reservation_id=uuid.uuid4() if reserved else None,
        finished_at=NOW if closed else None,
        cost=(0 if free else 3_200_000) if closed else None,
        platform_cost=0 if closed else None,
        input_tokens=None,
        output_tokens=None,
    )


async def test_gecerli_durum_birlesimleri_tam_olarak_bunlar(engine: AsyncEngine) -> None:
    accepted = set()
    for status, error_code, started, reserved in itertools.product(
        STATUSES, [None, *ERROR_CODES], [False, True], [False, True]
    ):
        row = _combination(status, error_code, started, reserved)
        if await _accepts(engine, media_jobs, row):
            accepted.add((status, error_code, started, reserved))

    started_failures = {
        ("failed", code, True, True) for code in ERROR_CODES if code != "not_started"
    }
    assert accepted == {
        # Rezervin cevabı bekleniyor. Cevap kaybolup yeniden gelirse rezerv kimliği yazılmış
        # olabilir.
        ("reserving", None, False, False),
        ("reserving", None, False, True),
        ("reserved", None, False, True),
        ("running", None, True, True),
        ("completed", None, True, True),
        # reserving'den kapanan işin rezervi yoktur.
        ("failed", "not_started", False, False),
        ("failed", "not_started", False, True),
        *started_failures,
    }
    assert len(accepted) == 12


async def test_kurallara_uyan_is_ve_dosyasi_yazilir(engine: AsyncEngine) -> None:
    job = _job()

    assert await _accepts(engine, media_jobs, job)
    assert await _accepts(engine, media_files, _file(job))


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"kind": "video"}, "kind"),
        ({"pricing": "ucretsiz"}, "pricing"),
        ({"status": "failed", "error_code": "bilinmiyor"}, "error_code"),
        ({"error_code": "timeout"}, "failed_has_error"),
        ({"unit": "image", "unit_price": 1}, "pricing_fields"),
        ({"pricing": "unit", "unit": "image", "unit_price": 1}, "pricing_fields"),
        ({"typical_cost": 3_300_001}, "typical_le_estimated"),
        ({"prompt_bytes": 0}, "prompt_bytes"),
        ({"prompt_bytes": 16_001}, "prompt_bytes"),
        ({"max_duration_seconds": 0}, "max_duration_seconds"),
        ({"width": 0}, "dimensions"),
        ({"cost": -1}, "non_negative"),
        ({"output_tokens": -1}, "non_negative"),
        ({"file_id": None}, "started_has_file"),
        ({"finished_at": None}, "finished_has_cost"),
        ({"cost": None}, "finished_has_cost"),
        ({"status": "running"}, "finished_has_cost"),
        ({"status": "reserved", "started_at": None, "file_id": None}, "finished_has_cost"),
    ],
)
async def test_tutarsiz_is_reddedilir(
    engine: AsyncEngine, changes: dict[str, Any], constraint: str
) -> None:
    error = await _rejected_by(engine, media_jobs, _job(**changes))

    assert f"ck_tbl_media_jobs_{constraint}" in error


async def test_bilinmeyen_durum_reddedilir(engine: AsyncEngine) -> None:
    # Bilinmeyen durum birden çok kuralı bozar. PostgreSQL kuralları ada göre sırayla denetler
    # ve ilk bozulanı söyler, bu yüzden burada yalnızca reddedildiğine bakılır.
    error = await _rejected_by(engine, media_jobs, _job(status="bitti"))

    assert "ck_tbl_media_jobs_" in error


async def test_butun_kurallar_veritabaninda_adlariyla_durur(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        names = set(
            (
                await connection.execute(
                    text(
                        "SELECT conname FROM pg_constraint WHERE conrelid IN"
                        " ('tbl_media_jobs'::regclass, 'tbl_media_files'::regclass)"
                        " AND contype = 'c'"
                    )
                )
            ).scalars()
        )

    jobs = {
        "kind",
        "status",
        "pricing",
        "error_code",
        "failed_has_error",
        "pricing_fields",
        "typical_le_estimated",
        "prompt_bytes",
        "max_duration_seconds",
        "dimensions",
        "non_negative",
        "reservation_when_held",
        "started_reserved",
        "started_has_file",
        "started_when",
        "finished_has_cost",
        "not_started_free",
    }
    files = {
        "origin",
        "origin_links",
        "object_key",
        "content_type",
        "size_bytes",
        "dimensions",
        "key_state",
    }
    assert names == {f"ck_tbl_media_jobs_{name}" for name in jobs} | {
        f"ck_tbl_media_files_{name}" for name in files
    }


async def test_rezervi_olmayan_tamamlanmis_is_reddedilir(engine: AsyncEngine) -> None:
    error = await _rejected_by(engine, media_jobs, _job(reservation_id=None))

    # İki kural da bunu yakalar. PostgreSQL ilk bozulanı ada göre sırayla söyler.
    assert "ck_tbl_media_jobs_reservation_when_held" in error


async def test_baslamadan_kapanan_isin_tutari_sifirdir(engine: AsyncEngine) -> None:
    row = _combination("failed", "not_started", started=False, reserved=True) | {"cost": 1}

    error = await _rejected_by(engine, media_jobs, row)

    assert "ck_tbl_media_jobs_not_started_free" in error


async def test_ayni_mesaja_ikinci_is_acilamaz(engine: AsyncEngine) -> None:
    first = _job()
    assert await _accepts(engine, media_jobs, first)

    error = await _rejected_by(engine, media_jobs, _job(message_id=first["message_id"]))

    assert "uq_tbl_media_jobs_message_id" in error


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"origin": "kopya"}, "origin"),
        ({"conversation_id": None}, "origin_links"),
        ({"origin": "uploaded"}, "origin_links"),
        ({"object_key": f"{uuid.uuid4()}/baska"}, "object_key"),
        ({"content_type": "image/svg+xml"}, "content_type"),
        ({"content_type": "text/html"}, "content_type"),
        ({"size_bytes": 0}, "size_bytes"),
        ({"size_bytes": MAX_FILE_BYTES + 1}, "size_bytes"),
        ({"height": 0}, "dimensions"),
        ({"deleted_at": NOW}, "key_state"),
        ({"key_encrypted": None, "master_key_id": None}, "key_state"),
        ({"master_key_id": None}, "key_state"),
    ],
)
async def test_tutarsiz_dosya_reddedilir(
    engine: AsyncEngine, changes: dict[str, Any], constraint: str
) -> None:
    job = _job()
    assert await _accepts(engine, media_jobs, job)

    error = await _rejected_by(engine, media_files, _file(job, **changes))

    assert f"ck_tbl_media_files_{constraint}" in error


async def test_silinmis_dosyanin_anahtari_yoktur(engine: AsyncEngine) -> None:
    job = _job()
    assert await _accepts(engine, media_jobs, job)
    deleted = _file(job, deleted_at=NOW, key_encrypted=None, master_key_id=None)

    assert await _accepts(engine, media_files, deleted)


async def test_yuklenen_dosyanin_isi_yoktur(engine: AsyncEngine) -> None:
    job = _job()
    assert await _accepts(engine, media_jobs, job)
    uploaded = _file(job, id=uuid.uuid4(), origin="uploaded", job_id=None, conversation_id=None)

    assert await _accepts(engine, media_files, uploaded)


async def test_dosyasi_olan_is_silinemez(engine: AsyncEngine) -> None:
    job = _job()
    assert await _accepts(engine, media_jobs, job)
    assert await _accepts(engine, media_files, _file(job))

    with pytest.raises(IntegrityError, match="fk_tbl_media_files_job_id_tbl_media_jobs"):
        async with engine.begin() as connection:
            await connection.execute(delete(media_jobs).where(media_jobs.c.id == job["id"]))


async def test_ayni_mesaja_ikinci_iptal_izi_yazilamaz(engine: AsyncEngine) -> None:
    message_id = uuid.uuid4()
    assert await _accepts(engine, job_cancellations, {"message_id": message_id})

    assert not await _accepts(engine, job_cancellations, {"message_id": message_id})
