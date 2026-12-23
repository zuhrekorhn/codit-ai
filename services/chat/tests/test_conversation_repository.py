"""Sohbetin ve mesajların gerçek PostgreSQL'de şifreli kaydedilmesi."""

import asyncio
import uuid
from dataclasses import replace

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.conversation_summaries import SqlConversationSummaries
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import (
    conversations,
    idempotency_keys,
    message_contents,
    messages,
)
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    AnswerInProgressError,
    ConversationNotFoundError,
    ModelPreference,
    NewConversation,
    NewTurn,
    NewVersion,
    RecordedRequest,
    RequestAlreadyRecordedError,
    RequestKey,
    Selection,
)
from chat_service.domain.history import Answer, AttachedImage, Turn
from chat_service.domain.owner import Member
from chat_service.ports.content_cipher import DecryptionError

pytestmark = pytest.mark.anyio
WORKSPACE = uuid.uuid4()
USER = uuid.uuid4()
OWNER = Member(WORKSPACE, USER)
MODEL = uuid.uuid4()
AUTO = ModelPreference("auto", None)


@pytest.fixture
def repository(engine: AsyncEngine, cipher: DataKeyCipher) -> SqlConversationRepository:
    return SqlConversationRepository(engine, cipher)


def _conversation(preference: ModelPreference = AUTO) -> NewConversation:
    return NewConversation(uuid.uuid4(), Member(WORKSPACE, USER), "Gizli başlık", preference)


def _turn(seq: int = 1, text: str = "Gizli soru") -> NewTurn:
    selection = Selection("auto", None, MODEL, None, None, "none")
    return NewTurn(seq, uuid.uuid4(), (TextPart(text),), uuid.uuid4(), selection)


def _version(variant: int = 2) -> NewVersion:
    selection = Selection("auto", None, MODEL, None, None, "none")
    return NewVersion(1, variant, uuid.uuid4(), selection)


def _key(request_hash: str = "hash") -> RequestKey:
    return RequestKey(uuid.uuid4(), request_hash)


async def _fail(engine: AsyncEngine, turn: NewTurn | NewVersion) -> None:
    """Cevabı kapatır. Sonucu yazan gerçek kod üreticiyle birlikte gelecek."""
    async with engine.begin() as connection:
        await connection.execute(
            update(messages)
            .where(messages.c.id == turn.answer_id)
            .values(status="failed", error_code="timeout")
        )


async def _count(engine: AsyncEngine) -> tuple[int, int]:
    async with engine.connect() as connection:
        rows = [
            (await connection.execute(select(func.count()).select_from(table))).scalar_one()
            for table in (conversations, messages)
        ]
    return rows[0], rows[1]


async def test_ilk_mesaj_sohbeti_acar(repository: SqlConversationRepository) -> None:
    preference = ModelPreference("manual", MODEL)
    conversation, turn = _conversation(preference), _turn()

    await repository.start(conversation, turn, _key())

    state = await repository.load(OWNER, conversation.id)
    assert state.preference == preference
    assert state.turns == (Turn(turn.question, (Answer(1, "pending", ()),)),)
    assert (state.next_seq, state.open_answer_id) == (2, turn.answer_id)
    assert state.latest_answer_id == turn.answer_id


async def test_bekleyen_cevap_secimi_tasir(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    turn = _turn()
    await repository.start(_conversation(), turn, _key())

    async with engine.connect() as connection:
        row = (
            await connection.execute(select(messages).where(messages.c.id == turn.answer_id))
        ).one()
    assert (row.model_id, row.selection_mode, row.classifier_version) == (MODEL, "auto", "none")
    assert row.reservation_id is None


async def test_metin_ve_baslik_veritabaninda_okunamaz(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    await repository.start(_conversation(), _turn(), _key())

    async with engine.connect() as connection:
        title = (await connection.execute(select(conversations.c.title_encrypted))).scalar_one()
        body = (await connection.execute(select(message_contents.c.body_encrypted))).scalar_one()
    assert b"Gizli" not in title + body


async def test_yeni_mesaj_sonraki_siraya_yazilir(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    conversation, first, second = _conversation(), _turn(1, "Soru 1"), _turn(2, "Soru 2")
    await repository.start(conversation, first, _key())
    await _fail(engine, first)

    await repository.add_turn(OWNER, conversation.id, second, _key(), after=first.answer_id)

    state = await repository.load(OWNER, conversation.id)
    assert state.turns == (
        Turn(first.question, (Answer(1, "failed", ()),)),
        Turn(second.question, (Answer(1, "pending", ()),)),
    )
    assert (state.next_seq, state.open_answer_id) == (3, second.answer_id)


async def test_baska_alanin_ve_silinmis_sohbet_bulunamaz(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    conversation, turn = _conversation(), _turn()
    await repository.start(conversation, turn, _key())
    await _fail(engine, turn)

    async def assert_not_found(owner: Member) -> None:
        with pytest.raises(ConversationNotFoundError):
            await repository.load(owner, conversation.id)
        with pytest.raises(ConversationNotFoundError):
            await repository.add_turn(
                owner, conversation.id, _turn(2), _key(), after=turn.answer_id
            )
        with pytest.raises(ConversationNotFoundError):
            await repository.add_version(
                owner, conversation.id, _version(), _key(), after=turn.answer_id
            )

    await assert_not_found(Member(uuid.uuid4(), uuid.uuid4()))
    async with engine.begin() as connection:
        await connection.execute(
            update(conversations).values(deleted_at=func.now(), purge_after=func.now())
        )
    await assert_not_found(OWNER)
    assert await _count(engine) == (1, 2)


async def test_istek_anahtariyla_bulunur(repository: SqlConversationRepository) -> None:
    turn, key = _turn(), _key()
    assert await repository.find_request(OWNER, key.key) is None

    await repository.start(_conversation(), turn, key)

    recorded = await repository.find_request(OWNER, key.key)
    assert recorded == RecordedRequest("hash", turn.answer_id)
    assert await repository.find_request(Member(uuid.uuid4(), uuid.uuid4()), key.key) is None


async def test_istegin_hashi_veritabaninda_okunamaz(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    await repository.start(_conversation(), _turn(), _key("gizli-hash"))

    async with engine.connect() as connection:
        row = (await connection.execute(select(idempotency_keys))).one()
    assert b"gizli-hash" not in row.request_hash_encrypted


async def test_baska_cevaba_tasinan_hash_acilmaz(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    key = _key()
    await repository.start(_conversation(), _turn(), key)
    async with engine.begin() as connection:
        await connection.execute(update(idempotency_keys).values(message_id=uuid.uuid4()))

    with pytest.raises(DecryptionError):
        await repository.find_request(OWNER, key.key)


async def test_ayni_istek_ayni_anda_iki_kez_gelirse_tek_sohbet_acilir(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    key, turns = _key(), [_turn(), _turn()]

    results = await asyncio.gather(
        *(repository.start(_conversation(), turn, key) for turn in turns), return_exceptions=True
    )

    winner = turns[results.index(None)]
    (error,) = [result for result in results if result is not None]
    assert isinstance(error, RequestAlreadyRecordedError)
    assert error.recorded == RecordedRequest("hash", winner.answer_id)
    assert await _count(engine) == (1, 2)


async def test_ayni_anda_gelen_iki_mesajdan_biri_kaydedilir(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    conversation, first, turns = _conversation(), _turn(), [_turn(2), _turn(2)]
    await repository.start(conversation, first, _key())
    await _fail(engine, first)

    results = await asyncio.gather(
        *(
            repository.add_turn(OWNER, conversation.id, turn, _key(), after=first.answer_id)
            for turn in turns
        ),
        return_exceptions=True,
    )

    winner = turns[results.index(None)]
    (error,) = [result for result in results if result is not None]
    assert isinstance(error, AnswerInProgressError)
    assert error.answer_id == winner.answer_id
    assert await _count(engine) == (1, 4)


async def test_gecmis_okunduktan_sonra_sohbet_ilerlediyse_mesaj_yazilmaz(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    conversation, first, second, stale_key = _conversation(), _turn(), _turn(2), _key()
    await repository.start(conversation, first, _key())
    await _fail(engine, first)
    await repository.add_turn(OWNER, conversation.id, second, _key(), after=first.answer_id)
    await _fail(engine, second)

    # Bu istek geçmişi ikinci sıra eklenmeden önce okumuştu.
    with pytest.raises(AnswerInProgressError) as caught:
        await repository.add_turn(
            OWNER, conversation.id, _turn(2), stale_key, after=first.answer_id
        )

    assert caught.value.answer_id == second.answer_id
    # Anahtar da geri alındı, aynı istek yeniden denenebilir.
    assert await repository.find_request(OWNER, stale_key.key) is None


async def test_yeni_surum_ayni_siraya_yazilir(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    conversation, turn, version = _conversation(), _turn(), _version()
    await repository.start(conversation, turn, _key())
    await _fail(engine, turn)

    await repository.add_version(OWNER, conversation.id, version, _key(), after=turn.answer_id)

    state = await repository.load(OWNER, conversation.id)
    assert state.turns == (
        Turn(turn.question, (Answer(1, "failed", ()), Answer(2, "pending", ()))),
    )
    assert (state.next_seq, state.latest_answer_id) == (2, version.answer_id)
    assert state.open_answer_id == version.answer_id


async def test_gecmis_okunduktan_sonra_yeniden_uretildiyse_mesaj_yazilmaz(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    conversation, turn, version = _conversation(), _turn(), _version()
    await repository.start(conversation, turn, _key())
    await _fail(engine, turn)
    await repository.add_version(OWNER, conversation.id, version, _key(), after=turn.answer_id)
    await _fail(engine, version)

    # Sıra numarası doğru, ama bu istek geçmişi yeni sürümden önce okumuştu.
    with pytest.raises(AnswerInProgressError) as caught:
        await repository.add_turn(OWNER, conversation.id, _turn(2), _key(), after=turn.answer_id)

    assert caught.value.answer_id == version.answer_id
    assert await _count(engine) == (1, 3)


async def test_acik_cevap_varken_sohbete_yazilmaz(
    engine: AsyncEngine, repository: SqlConversationRepository
) -> None:
    conversation, turn = _conversation(), _turn()
    await repository.start(conversation, turn, _key())
    place = (OWNER, conversation.id)

    with pytest.raises(AnswerInProgressError):
        await repository.add_turn(*place, _turn(2), _key(), after=turn.answer_id)
    with pytest.raises(AnswerInProgressError):
        await repository.add_version(*place, _version(), _key(), after=turn.answer_id)

    assert await _count(engine) == (1, 2)


async def test_eklenen_gorseller_sirasiyla_geri_gelir(
    engine: AsyncEngine, cipher: DataKeyCipher, repository: SqlConversationRepository
) -> None:
    photos = (AttachedImage(uuid.uuid4(), 640, 480), AttachedImage(uuid.uuid4(), 2048, 1536))
    conversation = _conversation()
    first = replace(_turn(1), question=(), attached=photos)
    second = _turn(2)
    await repository.start(conversation, first, _key())
    await _fail(engine, first)
    await repository.add_turn(OWNER, conversation.id, second, _key(), after=first.answer_id)

    state = await repository.load(OWNER, conversation.id)
    context = await SqlConversationSummaries(engine, cipher).context(OWNER, conversation.id)

    assert [turn.attached for turn in state.turns] == [photos, ()]
    assert context is not None
    assert [turn.images for turn in context.turns] == [2, 0]
