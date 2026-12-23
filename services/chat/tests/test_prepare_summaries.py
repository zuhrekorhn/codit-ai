"""Eski bölümün arka planda özetlenmesi. Veritabanı gerçek, özetleyen model sahtedir."""

import asyncio
import uuid
from collections.abc import Sequence
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.conversation_summaries import SqlConversationSummaries
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import conversation_summaries, conversations
from chat_service.application.prepare_summaries import PrepareSummaries
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.history import Answer, HistoryMessage, Turn
from chat_service.domain.owner import Member, Owner
from chat_service.domain.summary import SummarySection
from chat_service.ports.summarizer import SummaryDisabledError, SummaryUnavailableError

pytestmark = pytest.mark.anyio
OWNER = Member(uuid.uuid4(), uuid.uuid4())
MODEL = uuid.uuid4()


def _turn(name: str) -> Turn:
    """Tek başına bir bölümü dolduran sıra."""
    return Turn((TextPart(name + "a" * 40_000),), (Answer(1, "completed", (TextPart("Tamam"),)),))


# Son iki sıra aynen kalır, ilk sekizi özetlenir.
TURNS = [_turn(str(number)) for number in range(10)]


class FakeSummarizer:
    """Bölümü sıranın adıyla özetler. broken'daki bölüm hata verir, gate bekletir."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.broken: set[str] = set()
        self.slow: set[str] = set()
        self.fails_once: set[str] = set()
        self.is_disabled = False
        self.gate = asyncio.Event()
        # Sekiz bölümün hepsi istendi.
        self.all_asked = asyncio.Event()
        self.running = 0
        self.most_running = 0

    async def summarize(self, model_id: uuid.UUID, messages: Sequence[HistoryMessage]) -> str:
        name = messages[0].content[0].text[0]
        self.asked.append(name)
        if len(self.asked) == 8:
            self.all_asked.set()
        self.running += 1
        self.most_running = max(self.most_running, self.running)
        try:
            await asyncio.sleep(0.01)
            if name in self.slow:
                await self.gate.wait()
        finally:
            self.running -= 1
        if self.is_disabled:
            raise SummaryDisabledError
        if name in self.broken or name in self.fails_once:
            self.fails_once.discard(name)
            raise SummaryUnavailableError("503")
        return f"Özet {name}"


class FakeCredits:
    is_full = False

    async def is_day_full(self, owner: Owner) -> bool:
        return self.is_full

    async def reserve(self, owner: Owner, answer_id: uuid.UUID, estimated_cost: int) -> None:
        raise NotImplementedError

    def cancel(self, answer_id: uuid.UUID) -> None:
        raise NotImplementedError


class Chat:
    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self.id = uuid.uuid4()
        self.engine = engine
        self.stored = SqlConversationSummaries(engine, cipher)
        self.summarizer = FakeSummarizer()
        self.credits = FakeCredits()
        self.preparing = self.copy()

    def copy(self) -> PrepareSummaries:
        """chat'in başka bir kopyası, aynı veritabanıyla."""
        return PrepareSummaries(self.stored, self.summarizer, self.credits)

    async def run(self, turns: Sequence[Turn] = TURNS) -> None:
        self.preparing.start(OWNER, self.id, turns, MODEL)
        await self.preparing.wait()

    async def texts(self) -> list[str]:
        return [section.text for section in await self.stored.sections(self.id)]

    async def set(self, **values: object) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(update(conversations).values(**values))

    async def until_all_asked(self) -> None:
        async with asyncio.timeout(5):
            await self.summarizer.all_asked.wait()


@pytest.fixture
async def chat(engine: AsyncEngine, cipher: DataKeyCipher) -> Chat:
    chat = Chat(engine, cipher)
    selection = Selection("auto", None, MODEL, None, None, "none")
    await SqlConversationRepository(engine, cipher).start(
        NewConversation(chat.id, OWNER, "Başlık", ModelPreference("auto", None)),
        NewTurn(1, uuid.uuid4(), (TextPart("Soru"),), uuid.uuid4(), selection),
        RequestKey(uuid.uuid4(), "hash"),
    )
    return chat


async def test_eski_bolumler_sirayla_ve_sifreli_yazilir(chat: Chat) -> None:
    await chat.run()

    sections = await chat.stored.sections(chat.id)
    assert sections == [
        SummarySection(number + 1, number + 1, f"Özet {number}", is_active=False)
        for number in range(8)
    ]
    assert chat.summarizer.most_running == 4
    async with chat.engine.connect() as connection:
        bodies = (await connection.execute(select(conversation_summaries.c.body_encrypted))).all()
    assert all("Özet".encode() not in row.body_encrypted for row in bodies)


async def test_ozetlenen_bolum_yeniden_ozetlenmez(chat: Chat) -> None:
    await chat.run()
    await chat.run([*TURNS, _turn("x")])

    assert len(chat.summarizer.asked) == 8


async def test_iki_kopya_ayni_bolumu_iki_kez_ozetlemez(chat: Chat) -> None:
    chat.summarizer.slow = {"0"}
    chat.preparing.start(OWNER, chat.id, TURNS, MODEL)
    await chat.until_all_asked()

    other = chat.copy()
    other.start(OWNER, chat.id, TURNS, MODEL)
    await other.wait()
    chat.summarizer.gate.set()
    await chat.preparing.wait()

    assert (len(chat.summarizer.asked), len(await chat.texts())) == (8, 8)


async def test_cikmayan_bolumden_sonrakiler_yazilmaz_sonra_yeniden_denenir(chat: Chat) -> None:
    chat.summarizer.broken = {"2"}
    await chat.run()
    assert await chat.texts() == ["Özet 0", "Özet 1"]

    chat.summarizer.broken = set()
    await chat.run([*TURNS, _turn("x"), _turn("y")])
    assert (await chat.texts())[:4] == ["Özet 0", "Özet 1", "Özet 2", "Özet 3"]


async def test_cikmayan_bolum_bir_kez_daha_istenir(chat: Chat) -> None:
    chat.summarizer.fails_once = {"2"}

    await chat.run()

    assert (len(await chat.texts()), len(chat.summarizer.asked)) == (8, 9)


async def test_ozet_kapaliysa_yeniden_istenmez(chat: Chat) -> None:
    chat.summarizer.is_disabled = True

    await chat.run()

    assert (await chat.texts(), len(chat.summarizer.asked)) == ([], 8)


async def test_dolu_sohbette_cikan_ozet_hemen_kullanilir(chat: Chat) -> None:
    # 12 sıra 480 KB, sınır 475 KB.
    await chat.run([*TURNS, _turn("x"), _turn("y")])

    sections = await chat.stored.sections(chat.id)
    assert sections
    assert all(section.is_active for section in sections)


async def test_silinen_sohbete_ozet_yazilmaz(chat: Chat) -> None:
    chat.summarizer.slow = {"0"}
    chat.preparing.start(OWNER, chat.id, TURNS, MODEL)
    await chat.until_all_asked()

    await chat.set(deleted_at=func.now(), purge_after=func.now())
    chat.summarizer.gate.set()
    await chat.preparing.wait()

    assert await chat.texts() == []


async def test_silinmis_sohbet_ozetlenmez(chat: Chat) -> None:
    await chat.set(deleted_at=func.now(), purge_after=func.now())

    await chat.run()

    assert chat.summarizer.asked == []


async def test_coken_kopyanin_ayirmasi_bes_dakikada_duser(chat: Chat) -> None:
    await chat.set(summary_started_at=func.now() - timedelta(minutes=4))
    await chat.run()
    assert chat.summarizer.asked == []

    await chat.set(summary_started_at=func.now() - timedelta(minutes=6))
    await chat.run()
    assert len(await chat.texts()) == 8


async def test_ayirmasi_dusen_kopya_yazmaz(chat: Chat) -> None:
    claim = await chat.stored.claim(chat.id)
    assert claim is not None
    await chat.set(summary_started_at=func.now() + timedelta(seconds=1))

    await chat.stored.finish(chat.id, claim, [SummarySection(1, 1, "Geç kaldı", is_active=False)])

    assert await chat.texts() == []
    assert await chat.stored.claim(chat.id) is None


async def test_gunluk_sinir_doluyken_ozet_cikarilmaz(chat: Chat) -> None:
    chat.credits.is_full = True

    await chat.run()

    assert chat.summarizer.asked == []


async def test_kisa_sohbet_ozetlenmez(chat: Chat) -> None:
    await chat.run(TURNS[:9])

    assert chat.summarizer.asked == []


async def test_kapanista_bitmis_ozetler_kaydedilir(chat: Chat) -> None:
    chat.summarizer.slow = {"5"}
    chat.preparing.start(OWNER, chat.id, TURNS, MODEL)
    await chat.until_all_asked()
    await asyncio.sleep(0.1)

    await chat.preparing.shutdown()

    assert await chat.texts() == [f"Özet {number}" for number in range(5)]
    assert await chat.stored.claim(chat.id) is not None


async def test_sessiz_hazirlik_surerken_topla_denirse_ozet_bitince_kullanilir(chat: Chat) -> None:
    chat.summarizer.slow = {"0"}
    chat.preparing.start(OWNER, chat.id, TURNS, MODEL)
    await chat.until_all_asked()

    assert await chat.stored.claim(chat.id, use_now=True) is None
    chat.summarizer.gate.set()
    await chat.preparing.wait()

    assert all(section.is_active for section in await chat.stored.sections(chat.id))
