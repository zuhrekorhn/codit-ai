"""Görsel isteği (application/send_image.py): gerçek PostgreSQL, media-jobs sahte."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.messages import SqlMessageReader
from chat_service.adapters.tables import conversations, messages
from chat_service.application.read_messages import ReadMessages
from chat_service.application.send_image import SendImage
from chat_service.application.send_message import RequestKeyReusedError, RequestReplayedError
from chat_service.domain.content import Content, InvalidContentError, TextPart
from chat_service.domain.conversation import (
    AnswerInProgressError,
    CannotRegenerateError,
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.image import ImageOptions, ImageSize
from chat_service.domain.owner import Member
from chat_service.domain.requested_size import UnsupportedImageSizeError
from chat_service.ports.answer_limit import AnswerLimitError
from chat_service.ports.credits import InsufficientCreditError
from chat_service.ports.image_jobs import (
    CancelOutcome,
    ImageJobRefusedError,
    ImageJobRequest,
    ImageModelNotAvailableError,
    OpenedImageJob,
    StartOutcome,
)
from chat_service.ports.media_conversations import MediaJobsUnavailableError
from chat_service.ports.media_jobs import JobStatus

pytestmark = pytest.mark.anyio

OWNER = Member(uuid.uuid4(), uuid.uuid4())
MODEL, JOB = uuid.uuid4(), uuid.uuid4()
SQUARE = ImageOptions("square", "low")


class FakeJobs:
    def __init__(self) -> None:
        self.create_error: Exception | None = None
        # Modelin boyut tablosunda olmayan oranlar.
        self.missing_aspects: set[str] = set()
        self.status: JobStatus = "reserved"
        self.start_result: StartOutcome | Exception = "started"
        self.created: list[ImageJobRequest] = []
        self.started: list[tuple[uuid.UUID, str]] = []
        self.cancelled: list[uuid.UUID] = []

    async def create(self, request: ImageJobRequest) -> OpenedImageJob:
        self.created.append(request)
        if request.options.aspect in self.missing_aspects:
            raise ImageModelNotAvailableError
        if self.create_error is not None:
            raise self.create_error
        return OpenedImageJob(JOB, MODEL, self.status, None)

    async def start(self, message_id: uuid.UUID, prompt: str) -> StartOutcome:
        self.started.append((message_id, prompt))
        if isinstance(self.start_result, Exception):
            raise self.start_result
        return self.start_result

    async def cancel(self, message_id: uuid.UUID) -> CancelOutcome:
        self.cancelled.append(message_id)
        return "cancelled"


class FakeLimit:
    def __init__(self, full: bool = False) -> None:
        self.full = full
        self.counted = 0

    async def check(self, person_id: uuid.UUID) -> None:
        if self.full:
            raise AnswerLimitError(30)
        self.counted += 1


@pytest.fixture
def jobs() -> FakeJobs:
    return FakeJobs()


@pytest.fixture
def limit() -> FakeLimit:
    return FakeLimit()


@pytest.fixture
def send(engine: AsyncEngine, cipher: DataKeyCipher, jobs: FakeJobs, limit: FakeLimit) -> SendImage:
    return SendImage(SqlConversationRepository(engine, cipher), _read(engine, cipher), jobs, limit)


def _read(engine: AsyncEngine, cipher: DataKeyCipher) -> ReadMessages:
    return ReadMessages(SqlMessageReader(engine, cipher))


def _text(*parts: str) -> Content:
    return tuple(TextPart(part) for part in parts)


def _key(request_hash: str = "h") -> RequestKey:
    return RequestKey(uuid.uuid4(), request_hash)


async def _rows(engine: AsyncEngine) -> list[Any]:
    async with engine.connect() as connection:
        query = select(messages).order_by(messages.c.seq, messages.c.role.desc())
        return list((await connection.execute(query)).all())


async def test_sohbet_gorsel_istegiyle_acilir(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    key = _key()

    answer_id = await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, key)

    # Kimlik anahtardan türer, tekrar gelen istek aynı işi bulur.
    assert answer_id == uuid.uuid5(OWNER.workspace_id, str(key.key))
    (request,) = jobs.created
    assert (request.message_id, request.workspace_id, request.user_id) == (
        answer_id,
        OWNER.workspace_id,
        OWNER.user_id,
    )
    assert (request.model_id, request.options, request.prompt_bytes) == (None, SQUARE, 9)
    assert jobs.started == [(answer_id, "Kedi çiz")]
    question, answer = await _rows(engine)
    assert (question.role, question.image_aspect, question.image_quality) == (
        "user",
        "square",
        "low",
    )
    assert (answer.id, answer.status, answer.media_job_id, answer.model_id) == (
        answer_id,
        "pending",
        JOB,
        MODEL,
    )
    assert (answer.task_type, answer.classifier_version, answer.reservation_id) == (
        "image_generation",
        "none",
        None,
    )
    assert request.conversation_id == question.conversation_id


async def test_var_olan_sohbete_gorsel_eklenir(send: SendImage, engine: AsyncEngine) -> None:
    await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())
    await _close_answers(engine)
    conversation_id = (await _rows(engine))[0].conversation_id

    answer_id = await send.add_message(
        OWNER, conversation_id, _text("Köpek çiz"), ImageOptions("portrait", "medium"), _key()
    )

    rows = await _rows(engine)
    assert [(row.seq, row.role, row.image_aspect) for row in rows] == [
        (1, "user", "square"),
        (1, "assistant", "square"),
        (2, "user", "portrait"),
        (2, "assistant", "portrait"),
    ]
    assert rows[-1].id == answer_id


async def test_ayni_istek_tekrar_gelince_ikinci_is_acilmaz(send: SendImage, jobs: FakeJobs) -> None:
    key = _key()
    answer_id = await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, key)

    with pytest.raises(RequestReplayedError) as replayed:
        await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, key)

    assert replayed.value.answer_id == answer_id
    assert len(jobs.created) == 1


async def test_anahtar_baska_istekle_gelirse_reddedilir(send: SendImage) -> None:
    key = _key()
    await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, key)

    with pytest.raises(RequestKeyReusedError):
        await send.start_conversation(
            OWNER, _text("Köpek çiz"), SQUARE, RequestKey(key.key, "baska")
        )


async def test_kredi_reddinde_hicbir_sey_yazilmaz(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    jobs.create_error = InsufficientCreditError(0)

    with pytest.raises(InsufficientCreditError):
        await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())

    assert (await _rows(engine), jobs.cancelled, jobs.started) == ([], [], [])


async def test_media_jobs_cevap_vermezse_is_iptal_edilir(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    jobs.create_error = MediaJobsUnavailableError()

    with pytest.raises(MediaJobsUnavailableError):
        await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())

    assert len(jobs.cancelled) == 1
    assert await _rows(engine) == []


@pytest.mark.parametrize("error", [ImageJobRefusedError("job_cancelled")])
async def test_iptal_edilmis_anahtar_yeniden_kullanilamaz(
    send: SendImage, jobs: FakeJobs, error: Exception
) -> None:
    jobs.create_error = error

    with pytest.raises(RequestKeyReusedError):
        await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())


async def test_kapanmis_isin_anahtari_yeniden_kullanilamaz(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    jobs.status = "failed"

    with pytest.raises(RequestKeyReusedError):
        await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())

    assert await _rows(engine) == []


async def test_acik_cevap_varsa_is_iptal_edilir(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())
    conversation_id = (await _rows(engine))[0].conversation_id

    with pytest.raises(AnswerInProgressError):
        await send.add_message(OWNER, conversation_id, _text("Köpek çiz"), SQUARE, _key())

    # Açık cevap iş açılmadan görülür.
    assert len(jobs.created) == 1


async def test_yazarken_ilerleyen_sohbette_is_iptal_edilir(
    engine: AsyncEngine, cipher: DataKeyCipher, jobs: FakeJobs, limit: FakeLimit
) -> None:
    repository = SqlConversationRepository(engine, cipher)
    send = SendImage(repository, _read(engine, cipher), jobs, limit)
    await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())
    await _close_answers(engine)
    conversation_id = (await _rows(engine))[0].conversation_id

    class Racing(FakeJobs):
        async def create(self, request: ImageJobRequest) -> OpenedImageJob:
            # Okumadan sonra, yazmadan önce aynı sohbete başka bir görsel yazılır.
            await SendImage(repository, _read(engine, cipher), FakeJobs(), limit).add_message(
                OWNER, conversation_id, _text("Araya giren"), SQUARE, _key()
            )
            return await super().create(request)

    racing = Racing()
    with pytest.raises(AnswerInProgressError):
        await SendImage(repository, _read(engine, cipher), racing, limit).add_message(
            OWNER, conversation_id, _text("Köpek çiz"), SQUARE, _key()
        )

    assert racing.cancelled == [racing.created[0].message_id]


async def test_baslatilamayan_gorsel_iptal_edilir_mesaj_yine_doner(
    send: SendImage, jobs: FakeJobs
) -> None:
    jobs.start_result = MediaJobsUnavailableError()

    answer_id = await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())

    # Mesajı iptalin media.failed olayı kapatır, kullanıcı "Yeniden dene"yi görür.
    assert jobs.cancelled == [answer_id]


async def test_hiz_siniri_is_acmadan_once_sayilir(
    engine: AsyncEngine, cipher: DataKeyCipher, jobs: FakeJobs
) -> None:
    repository = SqlConversationRepository(engine, cipher)
    send = SendImage(repository, _read(engine, cipher), jobs, FakeLimit(full=True))

    with pytest.raises(AnswerLimitError):
        await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())

    assert jobs.created == []


@pytest.mark.parametrize("prompt", ["", "a" * 4001])
async def test_metin_sinirlari_denetlenir(send: SendImage, jobs: FakeJobs, prompt: str) -> None:
    with pytest.raises(InvalidContentError):
        await send.start_conversation(OWNER, _text(prompt), SQUARE, _key())

    assert jobs.created == []


async def test_parcalar_satir_sonuyla_birlesir_ve_sinira_girer(
    send: SendImage, jobs: FakeJobs
) -> None:
    with pytest.raises(InvalidContentError):
        await send.start_conversation(OWNER, _text("a" * 2000, "b" * 2000), SQUARE, _key())

    answer_id = await send.start_conversation(OWNER, _text("Kedi", "çiz"), SQUARE, _key())

    assert jobs.started == [(answer_id, "Kedi\nçiz")]


async def test_yeni_sohbetin_basligi_metinden_alinir(send: SendImage, engine: AsyncEngine) -> None:
    await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())

    async with engine.connect() as connection:
        row = (await connection.execute(select(conversations))).one()
    assert (row.selection_mode, row.selected_model_id) == ("auto", None)


async def test_yaziyla_istenen_gorsel_tarifle_cizilir(
    send: SendImage, jobs: FakeJobs, limit: FakeLimit, engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    preference = ModelPreference("auto", None, web_search=False)
    # Tarif çizildiği için uzun mesaj görselin metin sınırına takılmaz.
    question = _text("Bir kız çiz" + "." * 5_000)

    answer_id = await send.start_conversation(
        OWNER, question, None, _key(), preference=preference, drawing="Kısa saçlı kız"
    )

    assert jobs.started == [(answer_id, "Kısa saçlı kız")]
    assert jobs.created[0].options == ImageOptions("square", "medium")
    # SendMessage bu isteği saymıştı.
    assert limit.counted == 0
    row = (await _rows(engine))[0]
    state = await SqlConversationRepository(engine, cipher).load(OWNER, row.conversation_id)
    assert state.preference == preference
    assert (state.turns[0].question, state.turns[0].answers[0].content) == (
        question,
        _text("Kısa saçlı kız"),
    )


async def test_yeniden_olusturulan_gorsel_ayni_tarifi_kullanir(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    first = await send.start_conversation(
        OWNER, _text("Saçı kısa olsun"), None, _key(), drawing="Kısa saçlı kız"
    )
    await _close_answers(engine)
    second = await send.regenerate(OWNER, first, _key())
    await _close_answers(engine)

    third = await send.regenerate(OWNER, second, _key())

    assert jobs.started[1:] == [(second, "Kısa saçlı kız"), (third, "Kısa saçlı kız")]


async def test_yaziyla_istenen_gorsel_sohbetteki_son_ayari_kullanir(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    portrait = ImageOptions("portrait", "low")
    await send.start_conversation(OWNER, _text("Kedi çiz"), portrait, _key())
    await _close_answers(engine)
    conversation_id = (await _rows(engine))[0].conversation_id

    await send.add_message(
        OWNER, conversation_id, _text("Gece olsun"), None, _key(), drawing="Kedi"
    )

    assert jobs.created[1].options == portrait


async def test_yazilan_boyut_oranla_kaydedilir_yeniden_uretimde_ve_sonraki_istekte_kalir(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    # Boyut kullanıcının metninden okunur, tarifte yazması gerekmez.
    first = await send.start_conversation(
        OWNER, _text("800x200 piksel elma çiz"), None, _key(), drawing="Kırmızı elma"
    )
    await _close_answers(engine)
    conversation_id = (await _rows(engine))[0].conversation_id
    await send.regenerate(OWNER, first, _key())
    await _close_answers(engine)
    await send.add_message(
        OWNER, conversation_id, _text("Yeşil olsun"), None, _key(), drawing="Yeşil elma"
    )
    await _close_answers(engine)
    # Menüden yeni bir ayar seçildi, eski boyut kalmaz.
    await send.add_message(OWNER, conversation_id, _text("Kedi çiz"), SQUARE, _key())

    assert [request.options.aspect for request in jobs.created] == ["wide"] * 3 + ["square"]
    rows = await _rows(engine)
    sizes = {(row.seq, row.image_width, row.image_height) for row in rows}
    assert (len(rows), sizes) == (7, {(1, 800, 200), (2, 800, 200), (3, None, None)})
    # Kırpılacak görselin istemine not eklenir, kaydedilen tarife eklenmez.
    assert "üst ve alt kenarları" in jobs.started[0][1]
    assert jobs.started[0][1] == jobs.started[1][1]
    assert jobs.created[0].prompt_bytes == len(jobs.started[0][1].encode())
    message = await _read(engine, cipher).one(OWNER, first)
    assert message.image == ImageOptions("wide", "medium", ImageSize(800, 200))


async def test_modelde_genis_oran_yoksa_gorsel_yatay_cizilir(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    jobs.missing_aspects = {"wide"}

    await send.start_conversation(OWNER, _text("800x200 elma"), SQUARE, _key())

    assert [request.options.aspect for request in jobs.created] == ["wide", "landscape"]
    assert {row.image_aspect for row in await _rows(engine)} == {"landscape"}
    # Rezerv, gönderilen isteme göre açılır.
    assert jobs.created[1].prompt_bytes == len(jobs.started[0][1].encode())


async def test_yapilamayan_boyut_is_acilmadan_reddedilir(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    with pytest.raises(UnsupportedImageSizeError):
        await send.start_conversation(OWNER, _text("9000x9000 elma"), SQUARE, _key())

    assert (jobs.created, await _rows(engine)) == ([], [])


async def test_ayni_istek_metinle_cevaplandiysa_gorselin_isi_iptal_edilir(
    engine: AsyncEngine, cipher: DataKeyCipher, limit: FakeLimit
) -> None:
    """Yönlendirici aynı isteğin iki kopyasında farklı karar verebilir."""
    repository, key, text_answer = SqlConversationRepository(engine, cipher), _key(), uuid.uuid4()

    class Racing(FakeJobs):
        async def create(self, request: ImageJobRequest) -> OpenedImageJob:
            conversation = NewConversation(
                uuid.uuid4(), OWNER, "Kedi", ModelPreference("auto", None)
            )
            selection = Selection("auto", None, MODEL, None, None, "none")
            turn = NewTurn(1, uuid.uuid4(), _text("Kedi çiz"), text_answer, selection)
            await repository.start(conversation, turn, key)
            return await super().create(request)

    jobs = Racing()
    send = SendImage(repository, _read(engine, cipher), jobs, limit)
    with pytest.raises(RequestReplayedError) as replayed:
        await send.start_conversation(OWNER, _text("Kedi çiz"), None, key, drawing="Kedi")

    assert replayed.value.answer_id == text_answer
    assert (jobs.cancelled, jobs.started) == ([jobs.created[0].message_id], [])


async def _close_answers(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            messages.update()
            .where(messages.c.role == "assistant")
            .values(status="completed", completed_at=messages.c.created_at)
        )


async def test_gorsel_ayni_metin_ve_ayarla_yeni_surum_olarak_yeniden_olusturulur(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    first = await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())
    await _close_answers(engine)

    second = await send.regenerate(OWNER, first, _key())

    rows = await _rows(engine)
    assert [(row.seq, row.role, row.variant, row.image_aspect) for row in rows] == [
        (1, "user", 1, "square"),
        (1, "assistant", 1, "square"),
        (1, "assistant", 2, "square"),
    ]
    assert rows[-1].id == second
    assert (rows[-1].status, rows[-1].media_job_id) == ("pending", JOB)
    assert jobs.started[-1] == (second, "Kedi çiz")
    assert jobs.created[-1].options == SQUARE


async def test_yeniden_olusturma_tekrar_gelince_ikinci_is_acilmaz(
    send: SendImage, jobs: FakeJobs, engine: AsyncEngine
) -> None:
    first = await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())
    await _close_answers(engine)
    key = _key()
    second = await send.regenerate(OWNER, first, key)

    with pytest.raises(RequestReplayedError) as replayed:
        await send.regenerate(OWNER, first, key)

    assert replayed.value.answer_id == second
    assert len(jobs.created) == 2


async def test_bekleyen_gorsel_yeniden_olusturulamaz(send: SendImage, jobs: FakeJobs) -> None:
    first = await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())

    with pytest.raises(AnswerInProgressError):
        await send.regenerate(OWNER, first, _key())

    assert len(jobs.created) == 1


async def test_yalnizca_son_siranin_gorsel_cevabi_yeniden_olusturulur(
    send: SendImage, engine: AsyncEngine
) -> None:
    first = await send.start_conversation(OWNER, _text("Kedi çiz"), SQUARE, _key())
    await _close_answers(engine)
    conversation_id = (await _rows(engine))[0].conversation_id
    await send.add_message(OWNER, conversation_id, _text("Köpek çiz"), SQUARE, _key())
    await _close_answers(engine)
    question = (await _rows(engine))[0].id

    for message_id in (first, question):
        with pytest.raises(CannotRegenerateError):
            await send.regenerate(OWNER, message_id, _key())
