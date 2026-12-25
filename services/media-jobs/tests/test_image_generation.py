"""Tek bir işin görseli (application/image_generation.py). Sahte sağlayıcı, bellekte depo ve
sonuç kaydı, gerçek şifreyle. Veritabanı tarafı test_sql_job_results.py'de."""

import asyncio
import base64
import logging
import os
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from media_fakes import FakeImageProvider, FakeKeyFaults, png
from pydantic import SecretStr

from media_jobs_service.adapters import s3_file_store
from media_jobs_service.adapters.file_cipher import AesFileCipher
from media_jobs_service.application import image_generation
from media_jobs_service.application.image_generation import (
    GenerationParts,
    GeneratorLimits,
    ImageGeneration,
)
from media_jobs_service.domain.amounts import NO_USAGE, Amounts, Usage, amounts
from media_jobs_service.domain.job import ErrorCode, Job, PriceCopy
from media_jobs_service.ports.file_cipher import SealedFile
from media_jobs_service.ports.image_provider import (
    ImageInterruptedError,
    ImageKeyRefusedError,
    ImageRequest,
    ImageResult,
    ImageTimedOutError,
    ImageUnreadableError,
)
from media_jobs_service.ports.job_results import NewFile, ResultRejectedError
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio

SECRET = "gizli-istek-metni"
PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 200, 11_193_000, 3_268_000)
# Sahte sağlayıcının 1024² low görseli.
USAGE = Usage(34, 272)
FAST = GeneratorLimits(
    deadline=5.0,
    provider_timeout=2.0,
    save_budget=1.0,
    storage_worst=0.5,
    db_attempt=0.2,
    db_reserve=0.2,
    retry_delay=0.01,
)


def _job() -> Job:
    now = datetime.now(UTC)
    return Job(
        id=uuid.uuid4(),
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        model_id=uuid.uuid4(),
        requested_model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "low"},
        gateway_model_name="gorsel-model",
        size="1024x1024",
        width=1024,
        height=1024,
        prompt_bytes=len(SECRET),
        status="running",
        error_code=None,
        reservation_id=uuid.uuid4(),
        max_duration_seconds=300,
        price=PRICE,
        file_id=uuid.uuid4(),
        input_tokens=None,
        output_tokens=None,
        cost=None,
        platform_cost=None,
        cost_notes=(),
        usage_estimated=False,
        created_at=now,
        started_at=now,
        finished_at=None,
    )


class _Results:
    """Sonuç kaydı. Her çağrıda sıradaki cevabı verir: bir sonuç, bir hata ya da bekleme."""

    def __init__(self, complete: list[Any] | None = None, fail: list[Any] | None = None) -> None:
        self.complete_answers = complete or ["saved"]
        self.fail_answers = fail or ["failed"]
        self.completed: list[tuple[NewFile, Amounts]] = []
        self.failed: list[tuple[str, Amounts]] = []

    async def complete(self, job: Job, file: NewFile, amounts: Amounts) -> Any:
        self.completed.append((file, amounts))
        return await self._answer(self.complete_answers)

    async def fail(self, job: Job, code: str, amounts: Amounts) -> Any:
        self.failed.append((code, amounts))
        return await self._answer(self.fail_answers)

    @staticmethod
    async def _answer(answers: list[Any]) -> Any:
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if answer == "hang":
            await asyncio.Event().wait()
        if isinstance(answer, Exception):
            raise answer
        return answer


class _Store:
    def __init__(self, put_error: Exception | None = None) -> None:
        self.put_error = put_error
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []

    async def put(self, key: str, data: bytes, *, wait: float) -> None:
        self.objects[key] = data
        if self.put_error is not None:
            raise self.put_error

    async def get(self, key: str, expected_size: int, *, wait: float) -> bytes:
        return self.objects[key]

    async def delete(self, key: str, *, wait: float) -> None:
        self.deleted.append(key)
        self.objects.pop(key, None)


class _Provider:
    """Verilen işi yapan sağlayıcı: bir sonuç döner ya da hata fırlatır."""

    def __init__(self, answer: Callable[[ImageRequest], ImageResult]) -> None:
        self.answer = answer
        self.requests: list[ImageRequest] = []

    async def generate(self, request: ImageRequest) -> ImageResult:
        self.requests.append(request)
        return self.answer(request)


CIPHER = AesFileCipher(SecretStr(f"mk1={base64.b64encode(os.urandom(32)).decode()}"))


async def _run(
    provider: Any = None,
    results: _Results | None = None,
    store: _Store | None = None,
    limits: GeneratorLimits = FAST,
    cipher: Any = CIPHER,
) -> tuple[Job, _Results, _Store]:
    job, results, store = _job(), results or _Results(), store or _Store()
    parts = GenerationParts(
        provider or FakeImageProvider(), results, store, cipher, FakeKeyFaults()
    )
    await ImageGeneration(parts, limits, job, SECRET).run()
    return job, results, store


def _key(job: Job) -> str:
    return f"{job.workspace_id}/{job.file_id}"


async def test_gorsel_sifrelenip_depoya_yazilir_ve_is_tamamlanir() -> None:
    job, results, store = await _run()

    [(file, completed)] = results.completed
    assert results.failed == []
    assert completed == amounts("completed", PRICE, USAGE)
    assert (file.id, file.object_key, file.content_type) == (job.file_id, _key(job), "image/png")
    assert (file.width, file.height, file.size_bytes) == (1024, 1024, len(png(1024, 1024)))
    sealed = SealedFile(store.objects[_key(job)], file.key_encrypted, file.master_key_id)
    assert await CIPHER.open(file.id, sealed) == png(1024, 1024)


async def test_kullanim_bildirilmezse_tipik_tutar_yazilir() -> None:
    _, results, _ = await _run(FakeImageProvider("no_usage"))

    [(_, completed)] = results.completed
    assert completed == amounts("completed", PRICE, NO_USAGE)
    assert completed.usage_estimated


@pytest.mark.parametrize(
    ("provider", "code"),
    [
        (FakeImageProvider("reject"), "rejected"),
        (FakeImageProvider("error"), "provider_error"),
        (FakeImageProvider("slow", slow_seconds=10), "timeout"),
    ],
    ids=["red", "hata", "yavas"],
)
async def test_gorsel_gelmezse_is_hatasiyla_kapanir(provider: Any, code: ErrorCode) -> None:
    limits = replace(FAST, provider_timeout=0.1)

    _, results, store = await _run(provider, limits=limits)

    assert results.failed == [(code, amounts(code, PRICE))]
    assert (results.completed, store.objects, store.deleted) == ([], {}, [])


def _raises(error: Exception) -> Callable[[ImageRequest], ImageResult]:
    def answer(_: ImageRequest) -> ImageResult:
        raise error

    return answer


@pytest.mark.parametrize(
    ("error", "code", "usage"),
    [
        # LiteLLM 408 ya da 504 döndü. Sağlayıcı ücret almış olabilir, tipik tutar platforma.
        (ImageTimedOutError(), "timeout", NO_USAGE),
        # İstek gitti, cevap gelmeden bağlantı koptu.
        (ImageInterruptedError(), "interrupted", NO_USAGE),
        # 200 geldi ama okunamadı. Token'lar okunabildiyse ücret kesin yazılır.
        (ImageUnreadableError(34, 272), "save_failed", USAGE),
        (ImageUnreadableError(), "save_failed", NO_USAGE),
    ],
    ids=["sure", "kopma", "okunamayan-tokenli", "okunamayan-tokensiz"],
)
async def test_saglayicinin_hatasi_sozlesmedeki_sonuca_gider(
    error: Exception, code: ErrorCode, usage: Usage
) -> None:
    _, results, store = await _run(_Provider(_raises(error)))

    assert results.failed == [(code, amounts(code, PRICE, usage))]
    assert (results.completed, store.objects, store.deleted) == ([], {}, [])


async def test_okunamayan_cevabin_ucreti_kayda_gecer() -> None:
    # Tablo: save_failed'de token geldiyse token çarpı fiyat cost'a, tipik tutar platforma gitmez.
    _, results, _ = await _run(_Provider(_raises(ImageUnreadableError(34, 272))))

    [(_, failed)] = results.failed
    assert failed.cost > 0
    assert failed.platform_cost == 0
    assert (failed.input_tokens, failed.output_tokens) == (34, 272)


@pytest.mark.parametrize(
    ("data", "event"),
    [(b"<svg onload=alert(1)>", "media.unknown_file_type"), (png(8, 8), "media.file_too_large")],
    ids=["tur", "boyut"],
)
async def test_kabul_edilmeyen_dosya_save_failed_olur_ve_ucreti_yazilir(
    data: bytes, event: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(image_generation, "MAX_FILE_BYTES", len(png(8, 8)) - 1)

    _, results, store = await _run(_Provider(lambda _: ImageResult(data, 34, 272)))

    assert results.failed == [("save_failed", amounts("save_failed", PRICE, USAGE))]
    assert store.objects == {}
    assert event in [record.message for record in caplog.records]


async def test_png_nin_gercek_boyutu_saklanir(caplog: pytest.LogCaptureFixture) -> None:
    _, results, _ = await _run(_Provider(lambda _: ImageResult(png(512, 256), 34, 272)))

    [(file, _)] = results.completed
    assert (file.width, file.height) == (512, 256)
    assert "media.size_mismatch" in [record.message for record in caplog.records]


async def test_depoya_yazilamazsa_save_failed_olur_ve_nesne_silinir() -> None:
    job, results, store = await _run(store=_Store(put_error=UnavailableError("storage")))

    assert [code for code, _ in results.failed] == ["save_failed"]
    assert results.failed[0][1] == amounts("save_failed", PRICE, USAGE)
    # Yazma yarıda kalmış olabilir.
    assert store.deleted == [_key(job)]


async def test_depo_cagrisina_sure_yetmezse_yazma_hic_baslamaz() -> None:
    # Sağlayıcıdan sonra 1 sn kalıyor, depo ve veritabanı 2 sn istiyor.
    limits = replace(FAST, deadline=1.5, storage_worst=1.5, db_reserve=0.5, save_budget=0.4)

    _, results, store = await _run(limits=limits)

    assert [code for code, _ in results.failed] == ["save_failed"]
    assert (store.objects, store.deleted) == ({}, [])


async def test_is_bizden_once_kapandiysa_nesne_silinir(caplog: pytest.LogCaptureFixture) -> None:
    job, results, store = await _run(results=_Results(complete=["closed"]))

    assert (store.objects, store.deleted) == ({}, [_key(job)])
    assert results.failed == []
    assert "media.save_lost" in [record.message for record in caplog.records]


async def test_kayit_yeniden_denenir_takilan_deneme_de_kesilir(
    caplog: pytest.LogCaptureFixture,
) -> None:
    answers: list[Any] = ["hang", UnavailableError("postgres"), "saved"]

    job, results, store = await _run(results=_Results(complete=answers))

    assert len(results.completed) == 3
    assert [r.message for r in caplog.records].count("media.save_retried") == 2
    assert _key(job) in store.objects


async def test_kayit_son_tarihe_yetismezse_is_supurmeye_kalir(
    caplog: pytest.LogCaptureFixture,
) -> None:
    limits = replace(FAST, deadline=2.0)

    job, results, store = await _run(
        results=_Results(complete=[UnavailableError("postgres")]), limits=limits
    )

    # Nesne silinmez: belirsiz kalan bir commit onu kullanıyor olabilir.
    assert results.failed == []
    assert _key(job) in store.objects
    assert "media.not_saved" in [record.message for record in caplog.records]


async def test_kural_ihlalinde_is_bir_kez_save_failed_ile_kapanir() -> None:
    job, results, store = await _run(results=_Results(complete=[ResultRejectedError()]))

    assert len(results.completed) == 1
    assert [code for code, _ in results.failed] == ["save_failed"]
    assert store.deleted == [_key(job)]


async def test_onceki_kayit_commit_olduysa_nesne_silinmez() -> None:
    answers = _Results(complete=[ResultRejectedError()], fail=["completed"])

    job, _, store = await _run(results=answers)

    assert (store.deleted, list(store.objects)) == ([], [_key(job)])


async def test_kapanis_da_reddedilirse_gorev_hatasiz_biter(
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, results, _ = await _run(
        FakeImageProvider("error"), results=_Results(fail=[ResultRejectedError()])
    )

    assert len(results.failed) == 1
    assert "media.result_rejected" in [record.message for record in caplog.records]


async def test_beklenmeyen_hata_gorselden_once_interrupted_sonra_save_failed_olur(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(_: ImageRequest) -> ImageResult:
        raise RuntimeError(SECRET)

    class _BrokenCipher:
        def sealed_size(self, size: int) -> int:
            return size

        async def seal(self, file_id: uuid.UUID, content: bytes) -> SealedFile:
            raise RuntimeError(SECRET)

    _, before, _ = await _run(_Provider(broken))
    _, after, _ = await _run(cipher=_BrokenCipher())

    assert before.failed == [("interrupted", amounts("interrupted", PRICE))]
    assert after.failed == [("save_failed", amounts("save_failed", PRICE, USAGE))]
    errors = [r for r in caplog.records if r.message == "media.unexpected_error"]
    assert [r.error for r in errors] == ["RuntimeError", "RuntimeError"]  # type: ignore[attr-defined]
    assert all(r.exc_info is None for r in errors)


async def test_kesilen_is_saglayiciyi_beklemeden_interrupted_olur() -> None:
    job, results, store = _job(), _Results(), _Store()
    parts = GenerationParts(FakeImageProvider("hang"), results, store, CIPHER, FakeKeyFaults())
    generation = ImageGeneration(parts, FAST, job, SECRET)
    task = asyncio.create_task(generation.run())
    await asyncio.sleep(0.05)

    generation.interrupt(asyncio.get_running_loop().time() + 1)
    await asyncio.wait_for(task, 2)

    assert results.failed == [("interrupted", amounts("interrupted", PRICE))]


async def test_baslamadan_kesilen_is_saglayiciya_gitmez() -> None:
    provider = _Provider(lambda _: ImageResult(png(8, 8), 1, 1))
    results = _Results()
    generation = ImageGeneration(
        GenerationParts(provider, results, _Store(), CIPHER, FakeKeyFaults()), FAST, _job(), SECRET
    )

    generation.interrupt(asyncio.get_running_loop().time() + 1)
    await generation.run()

    assert provider.requests == []
    assert [code for code, _ in results.failed] == ["interrupted"]


async def test_metin_yalnizca_saglayiciya_gider(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    provider = _Provider(lambda _: ImageResult(b"bilinmeyen-tur", None, None))

    job, _, _ = await _run(provider)

    [request] = provider.requests
    assert (request.prompt, request.size, request.quality) == (SECRET, "1024x1024", "low")
    assert (request.width, request.height) == (1024, 1024)
    assert request.gateway_model_name == "gorsel-model"
    for record in caplog.records:
        assert SECRET not in record.getMessage()
        assert SECRET not in str(record.__dict__)
    assert SECRET not in repr(job)


def test_depo_suresi_adapter_inkiyle_ayni() -> None:
    assert GeneratorLimits().storage_worst == s3_file_store.STORAGE_WORST_SECONDS


def test_baslamamis_is_icin_kurulmaz() -> None:
    async def build() -> None:
        ImageGeneration(
            GenerationParts(FakeImageProvider(), _Results(), _Store(), CIPHER, FakeKeyFaults()),
            FAST,
            replace(_job(), file_id=None),
            SECRET,
        )

    with pytest.raises(ValueError, match="dosya kimliği"):
        asyncio.run(build())


async def _refused(key_id: uuid.UUID | None) -> tuple[_Provider, _Results, FakeKeyFaults]:
    def refuse(_: ImageRequest) -> ImageResult:
        raise ImageKeyRefusedError(401)

    provider, results, faults = _Provider(refuse), _Results(), FakeKeyFaults()
    job = replace(_job(), key_id=key_id, gateway_model_name="openai-2/gorsel-model")
    parts = GenerationParts(provider, results, _Store(), CIPHER, faults)
    await ImageGeneration(parts, FAST, job, SECRET).run()
    return provider, results, faults


async def test_reddedilen_anahtar_bildirilir_ama_gorsel_tekrar_edilmez() -> None:
    key_id = uuid.uuid4()

    provider, results, faults = await _refused(key_id)

    assert len(provider.requests) == 1
    assert [code for code, _ in results.failed] == ["provider_error"]
    assert faults.reported == [(key_id, "openai-2/gorsel-model", 401)]


async def test_kimligi_bilinmeyen_anahtar_bildirilmez() -> None:
    _, results, faults = await _refused(None)

    assert [code for code, _ in results.failed] == ["provider_error"]
    assert faults.reported == []


async def test_baska_hatalarda_anahtar_bildirilmez() -> None:
    faults = FakeKeyFaults()
    parts = GenerationParts(FakeImageProvider("error"), _Results(), _Store(), CIPHER, faults)

    await ImageGeneration(parts, FAST, replace(_job(), key_id=uuid.uuid4()), SECRET).run()

    assert faults.reported == []
