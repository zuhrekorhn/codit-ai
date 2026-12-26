"""Cevabın son durumunun, metninin ve olayının gerçek PostgreSQL'e birlikte yazılması."""

import asyncio
import json
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from codit_platform.db import create_engine
from jsonschema import Draft202012Validator
from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.messages import SqlMessageReader
from chat_service.adapters.tables import message_contents, messages, outbox
from chat_service.domain.completion import AnswerDone, AnswerFailed, KeyCost
from chat_service.domain.content import TextPart, WebSearch, WebSource
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.history import Answer
from chat_service.domain.owner import Member
from chat_service.ports.answers import StorageUnavailableError

pytestmark = pytest.mark.anyio
EVENTS = Path(__file__).parents[3] / "contracts" / "events"
WORKSPACE, USER, CONVERSATION, ANSWER, RESERVATION = (uuid.uuid4() for _ in range(5))
OWNER = Member(WORKSPACE, USER)
MODEL, BACKUP = uuid.uuid4(), uuid.uuid4()
DONE = AnswerDone(
    BACKUP, MODEL, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1", "low", 5
)
STOPPED = AnswerDone(
    MODEL, None, "cancelled", 12, 0, 0, 0, 300, 1500, None, None, 1, True, 90, "v1"
)
INTERRUPTED = AnswerFailed.without_usage(MODEL, "interrupted")
SEARCHED: dict[str, Any] = {
    "web_search_calls": 2,
    "web_search_cost": 2_000_000,
    "web_search_per_call": 1_000_000,
}


@pytest.fixture
async def conversations(engine: AsyncEngine, cipher: DataKeyCipher) -> SqlConversationRepository:
    """İçinde bekleyen bir cevap olan sohbet."""
    repository = SqlConversationRepository(engine, cipher)
    selection = Selection("manual", MODEL, MODEL, None, None, "none")
    await repository.start(
        NewConversation(
            CONVERSATION, Member(WORKSPACE, USER), "Başlık", ModelPreference("manual", MODEL)
        ),
        NewTurn(1, uuid.uuid4(), (TextPart("Soru"),), ANSWER, selection, RESERVATION),
        RequestKey(uuid.uuid4(), "hash"),
    )
    return repository


@pytest.fixture
def answers(
    engine: AsyncEngine, cipher: DataKeyCipher, conversations: SqlConversationRepository
) -> SqlAnswerRepository:
    return SqlAnswerRepository(engine, cipher)


async def _message(engine: AsyncEngine) -> Row[Any]:
    async with engine.connect() as connection:
        return (await connection.execute(select(messages).where(messages.c.id == ANSWER))).one()


async def _event(engine: AsyncEngine) -> tuple[str, dict[str, Any]]:
    """Yazılan tek olay. Sözleşmedeki şemaya uyduğunu da kontrol eder."""
    async with engine.connect() as connection:
        row = (await connection.execute(select(outbox))).one()
    schema = json.loads((EVENTS / f"{row.event_type}.v1.json").read_text(encoding="utf-8"))
    payload_schema = schema["properties"]["payload"]
    Draft202012Validator(
        payload_schema, format_checker=Draft202012Validator.FORMAT_CHECKER
    ).validate(row.payload)
    assert row.payload.keys() <= payload_schema["properties"].keys()
    return row.event_type, row.payload


async def test_biten_cevap_metni_ve_olayiyla_kaydedilir(
    engine: AsyncEngine, conversations: SqlConversationRepository, answers: SqlAnswerRepository
) -> None:
    await answers.start_streaming(ANSWER)
    assert (await _message(engine)).status == "streaming"

    assert await answers.complete(ANSWER, DONE, "Gizli cevap")

    state = await conversations.load(OWNER, CONVERSATION)
    assert state.turns[0].answers == (Answer(1, "completed", (TextPart("Gizli cevap"),)),)
    assert state.open_answer_id is None
    message = await _message(engine)
    assert (message.model_id, message.fallback_from_model_id) == (BACKUP, MODEL)
    assert (message.finish_reason, message.input_tokens, message.output_tokens) == ("stop", 12, 7)
    assert message.completed_at is not None
    event_type, payload = await _event(engine)
    assert event_type == "message.completed"
    assert (payload["message_id"], payload["workspace_id"]) == (str(ANSWER), str(WORKSPACE))
    assert (payload["user_id"], payload["cost"], payload["latency_ms"]) == (str(USER), 2, 840)
    assert payload["reservation_id"] == str(RESERVATION)
    assert payload["system_prompt_version"] == "v1"
    assert (payload["reasoning_effort"], payload["reasoning_tokens"]) == ("low", 5)
    assert "Gizli" not in json.dumps(payload, ensure_ascii=False)


async def test_anahtarlara_bolunen_tutar_olaya_yazilir(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    key_id = uuid.uuid4()

    assert await answers.complete(ANSWER, replace(DONE, key_costs=(KeyCost(key_id, 2),)), "38 TL")

    _, payload = await _event(engine)
    assert payload["key_costs"] == [{"key_id": str(key_id), "cost": 2}]


async def test_kaynaklar_sifreli_icerikte_durur_modele_ve_olaya_gitmez(
    engine: AsyncEngine,
    cipher: DataKeyCipher,
    conversations: SqlConversationRepository,
    answers: SqlAnswerRepository,
) -> None:
    source = WebSource("https://gizli.example/kur", "Gizli başlık")

    assert await answers.complete(ANSWER, replace(DONE, **SEARCHED, sources=(source,)), "38 TL")

    message = await SqlMessageReader(engine, cipher).get(OWNER, ANSWER)
    assert message is not None
    assert (message.content, message.web_search) == ((TextPart("38 TL"),), WebSearch((source,)))
    # Geçmiş yalnızca metni taşır.
    state = await conversations.load(OWNER, CONVERSATION)
    assert state.turns[0].answers == (Answer(1, "completed", (TextPart("38 TL"),)),)
    async with engine.connect() as connection:
        stored = (await connection.execute(select(message_contents.c.body_encrypted))).scalars()
        assert all(b"gizli.example" not in body for body in stored)
    _, payload = await _event(engine)
    assert SEARCHED.items() <= payload.items()
    assert "izli" not in json.dumps(payload, ensure_ascii=False)


async def test_kaynak_gelmese_de_arandigi_bilinir(
    engine: AsyncEngine, cipher: DataKeyCipher, answers: SqlAnswerRepository
) -> None:
    assert await answers.complete(ANSWER, replace(DONE, **SEARCHED), "Yağmurlu")

    message = await SqlMessageReader(engine, cipher).get(OWNER, ANSWER)
    assert message is not None
    assert message.web_search == WebSearch(())


async def test_aramadan_sonraki_hatanin_ucreti_olaya_yazilir(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    result = replace(INTERRUPTED, **SEARCHED, code="timeout", cost=2_000_000)

    assert await answers.fail(ANSWER, result)

    assert SEARCHED.items() <= (await _event(engine))[1].items()


async def test_metinsiz_durdurulan_cevabin_icerigi_bostur(
    engine: AsyncEngine, conversations: SqlConversationRepository, answers: SqlAnswerRepository
) -> None:
    assert await answers.complete(ANSWER, STOPPED, "")

    state = await conversations.load(OWNER, CONVERSATION)
    assert state.turns[0].answers == (Answer(1, "cancelled", ()),)
    assert (await _event(engine))[1]["finish_reason"] == "cancelled"


async def test_hatali_cevap_kodu_ve_olayiyla_kaydedilir(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    assert await answers.fail(ANSWER, INTERRUPTED)

    message = await _message(engine)
    assert (message.status, message.error_code) == ("failed", "interrupted")
    event_type, payload = await _event(engine)
    assert (event_type, payload["error_code"]) == ("message.failed", "interrupted")
    assert (payload["input_tokens"], payload["cost"]) == (None, 0)
    # Sonuç model'den gelmedi, hangi sürümün kullanıldığı bilinmiyor.
    assert payload["system_prompt_version"] is None
    assert payload["reasoning_effort"] is None
    assert (payload["latency_ms"], payload["cost_notes"]) == (None, ["cost_unknown"])


async def test_tamamlanan_cevabin_ek_tutari_olaya_yazilir(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    result = replace(
        DONE, platform_cost=3_000, fallback_from_cost=2_000, cost_notes=("failed_attempt",)
    )

    assert await answers.complete(ANSWER, result, "Cevap")

    _, payload = await _event(engine)
    # Ek tutar krediye esas olan cost'a karışmaz.
    assert (payload["cost"], payload["platform_cost"]) == (2, 3_000)
    assert payload["fallback_from_cost"] == 2_000
    assert payload["cost_notes"] == ["failed_attempt"]


async def test_hatanin_ek_tutari_ve_suresi_olaya_yazilir(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    result = replace(
        INTERRUPTED,
        code="timeout",
        platform_cost=60_000,
        cost_notes=("no_usage_reported",),
        latency_ms=90,
    )

    assert await answers.fail(ANSWER, result)

    _, payload = await _event(engine)
    assert (payload["cost"], payload["platform_cost"]) == (0, 60_000)
    assert (payload["cost_notes"], payload["latency_ms"]) == (["no_usage_reported"], 90)


async def test_notlari_bilinmeyen_tutar_olayda_kesin_gorunmez(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    assert await answers.complete(ANSWER, DONE, "Cevap")

    # Alan hiç yoksa notu usage çıkarır (contracts/events/README.md, Maliyet notları).
    assert "cost_notes" not in (await _event(engine))[1]


async def test_ayni_anda_kapatilan_cevapta_yalnizca_biri_kazanir(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    results = await asyncio.gather(
        answers.complete(ANSWER, DONE, "Cevap"), answers.fail(ANSWER, INTERRUPTED)
    )

    assert sorted(results) == [False, True]
    completed = results[0]
    assert (await _message(engine)).status == ("completed" if completed else "failed")
    # _event tek olay olduğunu da doğrular.
    assert (await _event(engine))[0] == ("message.completed" if completed else "message.failed")


async def test_kapanan_cevap_yeniden_akmaya_baslamaz(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    await answers.fail(ANSWER, INTERRUPTED)

    await answers.start_streaming(ANSWER)

    assert (await _message(engine)).status == "failed"


async def test_veritabanina_ulasilamazsa_yeniden_denenebilir_hata_gelir(
    cipher: DataKeyCipher,
) -> None:
    unreachable = create_engine("postgresql+psycopg://yok@127.0.0.1:1/yok")

    with pytest.raises(StorageUnavailableError):
        await SqlAnswerRepository(unreachable, cipher).fail(ANSWER, INTERRUPTED)


async def test_durdurma_istegi_cevabin_durumunu_degistirmez(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    assert await answers.find_cancelled([ANSWER]) == []

    assert await answers.request_cancel(OWNER, ANSWER)
    first = await _message(engine)
    assert await answers.request_cancel(OWNER, ANSWER)

    assert (first.status, first.cancel_requested_at is not None) == ("pending", True)
    # Düğmeye ikinci kez basmak ilk isteğin zamanını değiştirmez.
    assert (await _message(engine)).cancel_requested_at == first.cancel_requested_at
    assert await answers.find_cancelled([ANSWER, uuid.uuid4()]) == [ANSWER]


async def test_baskasinin_bitmis_ya_da_olmayan_cevabi_durdurulamaz(
    engine: AsyncEngine, answers: SqlAnswerRepository
) -> None:
    assert not await answers.request_cancel(Member(uuid.uuid4(), uuid.uuid4()), ANSWER)
    assert not await answers.request_cancel(OWNER, uuid.uuid4())
    await answers.complete(ANSWER, DONE, "Cevap")
    assert not await answers.request_cancel(OWNER, ANSWER)

    assert (await _message(engine)).cancel_requested_at is None
