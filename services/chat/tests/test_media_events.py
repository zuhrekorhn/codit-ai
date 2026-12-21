"""Görsel olaylarının cevap mesajına bağlanması, gerçek PostgreSQL ile, worker'ın işlediği gibi."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from codit_platform.cleanup import clean_up
from codit_platform.consumer import Outcome, process_event
from sqlalchemy import ScalarSelect, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository, SqlOpenAnswers
from chat_service.adapters.cleanup import cleanup_steps
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.messages import SqlMessageReader
from chat_service.adapters.saved_conversations import SqlSavedConversations
from chat_service.adapters.tables import (
    conversations,
    message_media_files,
    messages,
    processed_events,
)
from chat_service.adapters.waiting_images import SqlWaitingImages
from chat_service.application.cancel_answer import CancelAnswer
from chat_service.application.read_messages import ReadMessages
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.image import ImageOptions
from chat_service.domain.message import CannotCancelError
from chat_service.domain.owner import Member
from chat_service.ports.media_jobs import ImageResult
from chat_service.ports.model_service import ModelService
from chat_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "events" / "examples"
MODEL = uuid.uuid4()
FILES = [uuid.uuid4(), uuid.uuid4()]
OCCURRED_AT = "2026-12-21T10:00:00Z"
OWNER = Member(uuid.uuid4(), uuid.uuid4())


async def _image_answer(engine: AsyncEngine, cipher: DataKeyCipher) -> tuple[uuid.UUID, uuid.UUID]:
    """Görsel bekleyen tek sorulu bir sohbet. Cevabın ve işin kimliğini döner."""
    answer_id, job_id = uuid.uuid4(), uuid.uuid4()
    await SqlConversationRepository(engine, cipher).start(
        NewConversation(
            uuid.uuid4(),
            OWNER,
            "Başlık",
            ModelPreference("auto", None),
        ),
        NewTurn(
            1,
            uuid.uuid4(),
            (TextPart("bir deniz feneri çiz"),),
            answer_id,
            Selection("auto", None, MODEL, None, None, "none"),
        ),
        RequestKey(uuid.uuid4(), "hash"),
    )
    # Görsel işini chat'in kendisinin açması #635'te geliyor.
    async with engine.begin() as connection:
        # Sorunun ve cevabın ikisi de görselin ayarını taşır.
        await connection.execute(
            update(messages)
            .where(messages.c.seq == 1, messages.c.role == "user", messages.c.id != answer_id)
            .where(messages.c.conversation_id == _conversation_of(answer_id))
            .values(image_aspect="square", image_quality="low")
        )
        await connection.execute(
            update(messages)
            .where(messages.c.id == answer_id)
            .values(media_job_id=job_id, image_aspect="square", image_quality="low")
        )
    return answer_id, job_id


def _conversation_of(answer_id: uuid.UUID) -> ScalarSelect[uuid.UUID]:
    return select(messages.c.conversation_id).where(messages.c.id == answer_id).scalar_subquery()


def _event(
    kind: str, example: str, message_id: uuid.UUID, job_id: uuid.UUID, **extra: Any
) -> bytes:
    event = json.loads((EXAMPLES / f"media.{kind}.v1" / f"{example}.json").read_text("utf-8"))
    event["event_id"] = str(uuid.uuid4())
    event["occurred_at"] = OCCURRED_AT
    event["payload"] |= {"message_id": str(message_id), "job_id": str(job_id)} | extra
    return json.dumps(event).encode()


def _completed(message_id: uuid.UUID, job_id: uuid.UUID) -> bytes:
    files = [str(file_id) for file_id in FILES]
    return _event("completed", "valid-image", message_id, job_id, file_ids=files)


async def _process(engine: AsyncEngine, body: bytes) -> Outcome:
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _send(engine: AsyncEngine, body: bytes) -> None:
    assert await _process(engine, body) is Outcome.ACK


async def _answer(engine: AsyncEngine, answer_id: uuid.UUID) -> Any:
    async with engine.connect() as connection:
        query = select(messages).where(messages.c.id == answer_id)
        return (await connection.execute(query)).one()


async def _files(engine: AsyncEngine) -> list[tuple[uuid.UUID, uuid.UUID, int]]:
    async with engine.connect() as connection:
        query = select(message_media_files).order_by(message_media_files.c.position)
        return [(r.message_id, r.file_id, r.position) for r in await connection.execute(query)]


async def test_biten_gorsel_cevabi_tamamlar_ve_dosyalari_sirasiyla_baglar(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, job_id = await _image_answer(engine, cipher)

    await _send(engine, _completed(answer_id, job_id))

    answer = await _answer(engine, answer_id)
    assert (answer.status, answer.error_code) == ("completed", None)
    assert answer.completed_at == datetime(2026, 12, 21, 10, tzinfo=UTC)
    assert await _files(engine) == [(answer_id, FILES[0], 0), (answer_id, FILES[1], 1)]


async def test_hata_veren_gorsel_cevabi_hatali_yapar(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, job_id = await _image_answer(engine, cipher)

    await _send(engine, _event("failed", "valid", answer_id, job_id))

    answer = await _answer(engine, answer_id)
    assert (answer.status, answer.error_code) == ("failed", "timeout")
    assert await _files(engine) == []


async def test_karsiligi_olmayan_mesaj_sessizce_gecilir(engine: AsyncEngine) -> None:
    await _send(engine, _completed(uuid.uuid4(), uuid.uuid4()))

    assert await _files(engine) == []


async def test_baska_isin_olayi_cevaba_dokunmaz(engine: AsyncEngine, cipher: DataKeyCipher) -> None:
    answer_id, _ = await _image_answer(engine, cipher)

    await _send(engine, _completed(answer_id, uuid.uuid4()))

    assert (await _answer(engine, answer_id)).status == "pending"
    assert await _files(engine) == []


async def test_biten_cevaba_gelen_ikinci_sonuc_bir_sey_degistirmez(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, job_id = await _image_answer(engine, cipher)
    first, copy = _completed(answer_id, job_id), _completed(answer_id, job_id)
    failed = _event("failed", "valid", answer_id, job_id)

    outcomes = await asyncio.gather(*(_process(engine, b) for b in (first, first, copy)))

    assert {*outcomes, await _process(engine, failed)} == {Outcome.ACK}
    assert (await _answer(engine, answer_id)).status == "completed"
    assert len(await _files(engine)) == 2


async def test_bekci_gorsel_bekleyen_cevabi_kapatmaz(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, _ = await _image_answer(engine, cipher)
    async with engine.begin() as connection:
        await connection.execute(update(messages).values(created_at=func.now() - timedelta(days=1)))

    # Görselin durumuna bekçi değil, iş durumu kontrolü bakacak (#357).
    assert await SqlOpenAnswers(engine).find_stale(timedelta(minutes=10)) == []
    assert (await _answer(engine, answer_id)).status == "pending"


async def test_silinen_sohbetin_gorsel_baglantilari_da_silinir(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, job_id = await _image_answer(engine, cipher)
    await _send(engine, _completed(answer_id, job_id))
    async with engine.begin() as connection:
        await connection.execute(
            update(conversations).values(deleted_at=func.now(), purge_after=func.now())
        )

    await clean_up(cleanup_steps(engine), asyncio.Event())

    assert await _files(engine) == []


class _Model:
    """Durdurma çağrılarını sayan model servisi. Görselde hiç çağrılmamalı."""

    def __init__(self) -> None:
        self.cancelled: list[uuid.UUID] = []

    async def cancel(self, answer_id: uuid.UUID) -> None:
        self.cancelled.append(answer_id)


async def _conversation_id(engine: AsyncEngine, answer_id: uuid.UUID) -> uuid.UUID:
    async with engine.connect() as connection:
        query = select(messages.c.conversation_id).where(messages.c.id == answer_id)
        found: uuid.UUID = (await connection.execute(query)).scalar_one()
    return found


async def test_tamamlanan_gorsel_ayarlari_ve_dosyalariyla_okunur(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, job_id = await _image_answer(engine, cipher)
    await _send(engine, _completed(answer_id, job_id))

    conversation_id = await _conversation_id(engine, answer_id)
    turn = await SqlMessageReader(engine, cipher).turns(
        OWNER, conversation_id, before_seq=None, limit=1
    )

    assert turn is not None
    answer, question = turn
    assert (question.role, question.image, question.file_ids) == (
        "user",
        ImageOptions("square", "low"),
        (),
    )
    assert (answer.image, answer.file_ids) == (ImageOptions("square", "low"), tuple(FILES))
    assert answer.can_be_rated


async def test_gecmis_icin_okunan_sirada_gorsel_isaretlidir(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, job_id = await _image_answer(engine, cipher)
    await _send(engine, _completed(answer_id, job_id))

    state = await SqlConversationRepository(engine, cipher).load(
        OWNER, await _conversation_id(engine, answer_id)
    )

    (turn,) = state.turns
    assert turn.image == ImageOptions("square", "low")
    assert [answer.is_image for answer in turn.answers] == [True]


async def test_bekleyen_gorsel_durdurulamaz(engine: AsyncEngine, cipher: DataKeyCipher) -> None:
    answer_id, _ = await _image_answer(engine, cipher)
    model = _Model()
    cancel = CancelAnswer(
        SqlAnswerRepository(engine, cipher),
        cast(ModelService, model),
        ReadMessages(SqlMessageReader(engine, cipher)),
    )

    with pytest.raises(CannotCancelError):
        await cancel(OWNER, answer_id)

    assert (await _answer(engine, answer_id)).cancel_requested_at is None
    assert model.cancelled == []


async def test_silinen_sohbetin_bekleyen_gorseli_durdurulmaz(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, _ = await _image_answer(engine, cipher)

    stopped = await SqlSavedConversations(engine, cipher).delete(
        OWNER, await _conversation_id(engine, answer_id), timedelta(days=30)
    )

    assert stopped is None
    assert (await _answer(engine, answer_id)).cancel_requested_at is None


async def test_bekleyen_gorseli_olan_sohbet_zamani_gelince_kalici_silinir(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    """Görselin olayı hiç gelmese de sohbet beklemez. Geç biten dosyayı media-jobs siler."""
    await _image_answer(engine, cipher)
    async with engine.begin() as connection:
        await connection.execute(
            update(conversations).values(deleted_at=func.now(), purge_after=func.now())
        )

    await clean_up(cleanup_steps(engine), asyncio.Event())

    async with engine.connect() as connection:
        left = await connection.execute(select(func.count()).select_from(messages))
    assert left.scalar_one() == 0


async def test_bekci_yalnizca_suresi_gecen_gorseli_bulur(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    old_id, old_job = await _image_answer(engine, cipher)
    await _image_answer(engine, cipher)
    async with engine.begin() as connection:
        await connection.execute(
            update(messages)
            .where(messages.c.id == old_id)
            .values(created_at=func.now() - timedelta(minutes=4))
        )

    waiting = await SqlWaitingImages(engine).find_waiting(timedelta(minutes=3))

    assert [(image.id, image.job_id) for image in waiting] == [(old_id, old_job)]


async def test_bekci_gorseli_dosyalariyla_kapatir_sonra_gelen_olay_bir_sey_degistirmez(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, job_id = await _image_answer(engine, cipher)
    result = ImageResult("completed", None, tuple(FILES), datetime(2026, 12, 21, 9, tzinfo=UTC))

    assert await SqlWaitingImages(engine).close(answer_id, job_id, result)
    await _send(engine, _completed(answer_id, job_id))

    answer = await _answer(engine, answer_id)
    assert (answer.status, answer.completed_at) == (
        "completed",
        datetime(2026, 12, 21, 9, tzinfo=UTC),
    )
    assert await _files(engine) == [(answer_id, FILES[0], 0), (answer_id, FILES[1], 1)]


async def test_baslamamis_gorselin_bitis_zamani_veritabanindan_gelir(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    answer_id, job_id = await _image_answer(engine, cipher)

    closed = await SqlWaitingImages(engine).close(
        answer_id, job_id, ImageResult("failed", "not_started", (), None)
    )

    answer = await _answer(engine, answer_id)
    assert closed
    assert (answer.status, answer.error_code) == ("failed", "not_started")
    assert answer.completed_at is not None
