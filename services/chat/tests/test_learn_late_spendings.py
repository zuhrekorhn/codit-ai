"""Harcaması bilinmeyen hatanın olayı giden kutusunda bekler, tutar öğrenilince gönderilir."""

import asyncio
import dataclasses
import json
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from sqlalchemy import Row, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlOpenAnswers
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.late_spendings import SqlLateSpendings
from chat_service.adapters.tables import messages, outbox
from chat_service.application.learn_late_spendings import LearnLateSpendings
from chat_service.domain.completion import AnswerFailed, AnswerSpending, KeyCost
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Member
from chat_service.ports.model_service import SpendingUnavailableError

pytestmark = pytest.mark.anyio
SCHEMA = Path(__file__).parents[3] / "contracts" / "events" / "message.failed.v1.json"
MODEL, BACKUP = uuid.uuid4(), uuid.uuid4()
UNKNOWN = AnswerFailed.without_usage(MODEL, "connection_lost")
SPENT = AnswerSpending(
    False, BACKUP, MODEL, 12, 7, 300, 1500, 2, 5, ("counted_text",), True, 840, "v1", "low"
)
LOST = dataclasses.replace(SPENT, running=True, cost_notes=("counted_text", "cost_unknown"))


class FakeSpendings:
    """Her mesaj için verilen cevap. Mesaj yoksa kayıt da yoktur."""

    def __init__(self, answers: dict[uuid.UUID, AnswerSpending | Exception]) -> None:
        self._answers = answers
        self.asked: list[uuid.UUID] = []

    async def spending(self, answer_id: uuid.UUID) -> AnswerSpending | None:
        self.asked.append(answer_id)
        answer = self._answers.get(answer_id)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Failures:
    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self._engine = engine
        self._conversations = SqlConversationRepository(engine, cipher)

    async def add(
        self, result: AnswerFailed = UNKNOWN, *, age: timedelta = timedelta(0)
    ) -> uuid.UUID:
        """Verilen süre önce hatayla kapanmış bir cevap."""
        answer_id = uuid.uuid4()
        await self._conversations.start(
            NewConversation(
                uuid.uuid4(),
                Member(uuid.uuid4(), uuid.uuid4()),
                "Başlık",
                ModelPreference("auto", None),
            ),
            NewTurn(
                1,
                uuid.uuid4(),
                (TextPart("Soru"),),
                answer_id,
                Selection("auto", None, MODEL, None, None, "none"),
                reservation_id=uuid.uuid4(),
            ),
            RequestKey(uuid.uuid4(), "hash"),
        )
        assert await SqlOpenAnswers(self._engine).fail(answer_id, result)
        await self.change(
            answer_id,
            created_at=outbox.c.created_at - age,
            next_attempt_at=outbox.c.next_attempt_at - age,
        )
        return answer_id

    async def change(self, answer_id: uuid.UUID, **values: Any) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                update(outbox)
                .where(outbox.c.payload["message_id"].astext == str(answer_id))
                .values(**values)
            )

    async def event(self, answer_id: uuid.UUID) -> tuple[Row[Any], bool]:
        """Olay ve relay'in onu şimdi gönderip göndermeyeceği. Şemaya uyduğuna da bakar."""
        query = select(outbox, (outbox.c.next_attempt_at <= func.now()).label("due")).where(
            outbox.c.payload["message_id"].astext == str(answer_id)
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(query)).one()
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]["payload"]
        Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER).validate(
            row.payload
        )
        assert row.payload.keys() <= schema["properties"].keys()
        return row, row.due


@pytest.fixture
def failures(engine: AsyncEngine, cipher: DataKeyCipher) -> Failures:
    return Failures(engine, cipher)


async def _learn(engine: AsyncEngine, spendings: FakeSpendings) -> int:
    return await LearnLateSpendings(SqlLateSpendings(engine), spendings)()


async def test_harcamasi_bilinmeyen_hatanin_olayi_bir_saat_bekler(
    engine: AsyncEngine, failures: Failures
) -> None:
    answer_id = await failures.add()

    row, due = await failures.event(answer_id)
    assert not due
    assert row.next_attempt_at - row.created_at == timedelta(hours=1)
    # Kullanıcı hatayı beklemeden görür.
    async with engine.connect() as connection:
        status = select(messages.c.status).where(messages.c.id == answer_id)
        assert (await connection.execute(status)).scalar_one() == "failed"


@pytest.mark.parametrize(
    "result",
    [UNKNOWN.with_spending(SPENT), AnswerFailed.not_charged(MODEL, "model_unavailable")],
    ids=["tutar-biliniyor", "istek-gitmedi"],
)
async def test_tutari_bilinen_hata_beklemez_ve_sorulmaz(
    engine: AsyncEngine, failures: Failures, result: AnswerFailed
) -> None:
    answer_id = await failures.add(result)
    spendings = FakeSpendings({})

    assert (await failures.event(answer_id))[1]
    assert await _learn(engine, spendings) == 0
    assert spendings.asked == []


async def test_ogrenilen_harcama_olaya_yazilir_ve_olay_gonderilir(
    engine: AsyncEngine, failures: Failures
) -> None:
    answer_id = await failures.add()
    before, _ = await failures.event(answer_id)

    assert await _learn(engine, FakeSpendings({answer_id: SPENT})) == 1

    row, due = await failures.event(answer_id)
    assert due
    # Aynı olaydır: kimliği ve günü belirleyen zamanı değişmez.
    assert (row.id, row.created_at) == (before.id, before.created_at)
    changed = {key: value for key, value in row.payload.items() if value != before.payload[key]}
    assert changed == {
        "model_id": str(BACKUP),
        "fallback_from_model_id": str(MODEL),
        "input_tokens": 12,
        "output_tokens": 7,
        "input_per_mtok": 300,
        "output_per_mtok": 1500,
        "cost": 2,
        "platform_cost": 5,
        "cost_notes": ["counted_text"],
        "latency_ms": 840,
        "system_prompt_version": "v1",
        "reasoning_effort": "low",
    }


async def test_ogrenilen_harcamanin_anahtari_da_olaya_yazilir(
    engine: AsyncEngine, failures: Failures
) -> None:
    answer_id = await failures.add()
    key_id = uuid.uuid4()
    spent = dataclasses.replace(SPENT, key_costs=(KeyCost(key_id, 7),), fallback_from_cost=5)

    assert await _learn(engine, FakeSpendings({answer_id: spent})) == 1

    row, _ = await failures.event(answer_id)
    assert row.payload["key_costs"] == [{"key_id": str(key_id), "cost": 7}]
    assert row.payload["fallback_from_cost"] == 5


async def test_modelde_kayit_yoksa_olay_bilinmiyor_olarak_hemen_gider(
    engine: AsyncEngine, failures: Failures
) -> None:
    answer_id = await failures.add()

    assert await _learn(engine, FakeSpendings({})) == 0

    row, due = await failures.event(answer_id)
    assert due
    assert (row.payload["cost"], row.payload["cost_notes"]) == (0, ["cost_unknown"])


async def test_modele_ulasilamazsa_olay_bekler_ve_digerleri_de_sorulur(
    engine: AsyncEngine, failures: Failures
) -> None:
    down = await failures.add(age=timedelta(minutes=3))
    broken = await failures.add(age=timedelta(minutes=2))
    known = await failures.add()
    spendings = FakeSpendings(
        {down: SpendingUnavailableError("503"), broken: RuntimeError("hata"), known: SPENT}
    )

    assert await _learn(engine, spendings) == 1

    assert spendings.asked == [down, broken, known]
    assert [(await failures.event(id_))[1] for id_ in (down, broken, known)] == [False, False, True]


async def test_suren_cevap_beklenir_suresi_gecince_son_tahmin_alinir(
    engine: AsyncEngine, failures: Failures
) -> None:
    running = await failures.add(age=timedelta(minutes=4, seconds=50))
    crashed = await failures.add(age=timedelta(minutes=5, seconds=10))

    # model çöktüyse kaydı hep running kalır.
    assert await _learn(engine, FakeSpendings({running: LOST, crashed: LOST})) == 1

    assert not (await failures.event(running))[1]
    row, due = await failures.event(crashed)
    assert (due, row.payload["cost"]) == (True, 2)
    assert "cost_unknown" in row.payload["cost_notes"]


async def test_suresi_dolan_ya_da_gonderilen_olay_degistirilmez(
    engine: AsyncEngine, failures: Failures
) -> None:
    expired = await failures.add(age=timedelta(hours=1, seconds=5))
    sent_while_asking = await failures.add()

    class SentMeanwhile(FakeSpendings):
        async def spending(self, answer_id: uuid.UUID) -> AnswerSpending | None:
            await failures.change(
                answer_id, published_at=func.now(), next_attempt_at=outbox.c.created_at
            )
            return await super().spending(answer_id)

    spendings = SentMeanwhile({expired: SPENT, sent_while_asking: SPENT})

    assert await _learn(engine, spendings) == 0

    assert spendings.asked == [sent_while_asking]
    for answer_id in (expired, sent_while_asking):
        row, due = await failures.event(answer_id)
        assert (due, row.payload["cost"]) == (True, 0)


async def test_relay_denemesi_basarisiz_olan_olaya_dokunulmaz(
    engine: AsyncEngine, failures: Failures
) -> None:
    # Gitmiş ama onayı gelmemiş olabilir. İçeriği değişirse aynı kimlikle iki farklı olay çıkar.
    answer_id = await failures.add()
    await failures.change(answer_id, attempts=1)
    spendings = FakeSpendings({answer_id: SPENT})

    assert await _learn(engine, spendings) == 0
    assert spendings.asked == []


async def test_iki_worker_ayni_olayi_bir_kez_doldurur(
    engine: AsyncEngine, failures: Failures
) -> None:
    answer_id = await failures.add()
    spendings = FakeSpendings({answer_id: SPENT})

    learned = await asyncio.gather(_learn(engine, spendings), _learn(engine, spendings))

    assert sum(learned) == 1
    assert (await failures.event(answer_id))[0].payload["cost"] == 2
