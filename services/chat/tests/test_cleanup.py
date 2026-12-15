"""Silinme zamanı gelen sohbetlerin ve eski istek anahtarlarının gerçek PostgreSQL'de silinmesi."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from codit_platform.cleanup import clean_up
from sqlalchemy import Table, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.cleanup import cleanup_steps
from chat_service.adapters.conversation_claims import SqlConversationClaims
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.message_ratings import SqlMessageRatings
from chat_service.adapters.tables import (
    conversations,
    idempotency_keys,
    message_contents,
    message_ratings,
    messages,
    processed_events,
)
from chat_service.domain.completion import AnswerDone
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Guest, Member, Owner

pytestmark = pytest.mark.anyio
MODEL = uuid.uuid4()
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")
HOUR = timedelta(hours=1)


class Chats:
    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self._engine = engine
        self._conversations = SqlConversationRepository(engine, cipher)
        self._answers = SqlAnswerRepository(engine, cipher)
        self._ratings = SqlMessageRatings(engine)

    async def add(
        self,
        *,
        purge_in: timedelta | None = None,
        answered: bool = True,
        owner: Owner | None = None,
        age: timedelta = timedelta(),
    ) -> uuid.UUID:
        """Tek sorulu bir sohbet. purge_in: kalıcı silinmesine kalan süre, boşsa silinmemiştir."""
        conversation_id, answer_id = uuid.uuid4(), uuid.uuid4()
        auto = ModelPreference("auto", None)
        await self._conversations.start(
            NewConversation(
                conversation_id, owner or Member(uuid.uuid4(), uuid.uuid4()), "Başlık", auto
            ),
            NewTurn(
                1,
                uuid.uuid4(),
                (TextPart("Soru"),),
                answer_id,
                Selection("auto", None, MODEL, None, None, "none"),
            ),
            RequestKey(uuid.uuid4(), "hash"),
        )
        if answered:
            await self._answers.complete(answer_id, DONE, "Cevap")
            await self._ratings.set(answer_id, "like")
        await self._set(
            conversations,
            conversations.c.id == conversation_id,
            created_at=func.now() - age,
        )
        if purge_in is not None:
            await self._set(
                conversations,
                conversations.c.id == conversation_id,
                deleted_at=func.now() - timedelta(days=30),
                purge_after=func.now() + purge_in,
            )
        return conversation_id

    async def age_keys(self, age: timedelta) -> None:
        await self._set(idempotency_keys, created_at=func.now() - age)

    async def clean_up(self) -> None:
        await clean_up(cleanup_steps(self._engine), asyncio.Event())

    async def conversations(self) -> set[uuid.UUID]:
        async with self._engine.connect() as connection:
            return set((await connection.execute(select(conversations.c.id))).scalars())

    async def count(self, table: Table) -> int:
        async with self._engine.connect() as connection:
            query = select(func.count()).select_from(table)
            return int((await connection.execute(query)).scalar_one())

    async def _set(self, table: Table, *where: object, **values: object) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(update(table).where(*where).values(**values))  # type: ignore[arg-type]


@pytest.fixture
def chats(engine: AsyncEngine, cipher: DataKeyCipher) -> Chats:
    return Chats(engine, cipher)


async def test_zamani_gelen_sohbet_her_seyiyle_silinir(chats: Chats) -> None:
    await chats.add(purge_in=-HOUR)
    kept = {await chats.add(), await chats.add(purge_in=HOUR)}

    await chats.clean_up()

    assert await chats.conversations() == kept
    # Kalan her sohbetin bir sorusu ve beğenilmiş bir cevabı var. İstek anahtarı da birer tane.
    assert await chats.count(messages) == 4
    assert await chats.count(message_contents) == 4
    assert await chats.count(message_ratings) == 2
    assert await chats.count(idempotency_keys) == 2


async def test_uye_olmayan_misafirin_sohbeti_yedi_gun_sonra_silinir(
    engine: AsyncEngine, chats: Chats
) -> None:
    claimed_by = Member(uuid.uuid4(), uuid.uuid4())
    claimed = Guest(uuid.uuid4())
    kept = {
        await chats.add(owner=Guest(uuid.uuid4()), age=timedelta(days=6, hours=23)),
        await chats.add(age=timedelta(days=400)),
        await chats.add(owner=claimed, age=timedelta(days=8)),
    }
    await SqlConversationClaims(engine).claim(claimed, claimed_by)
    await chats.add(owner=Guest(uuid.uuid4()), age=timedelta(days=7, minutes=1))

    await chats.clean_up()

    assert await chats.conversations() == kept


async def test_bir_gruptan_cok_sohbet_de_silinir(
    chats: Chats, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("chat_service.adapters.cleanup.CONVERSATION_BATCH", 1)
    for _ in range(3):
        await chats.add(purge_in=-HOUR)

    await chats.clean_up()

    assert await chats.conversations() == set()


async def test_cevabi_akan_sohbet_cevap_bitmeden_silinmez(chats: Chats) -> None:
    # Silinseydi cevabın olayı hiç yayınlanmaz, usage ve billing onu öğrenemezdi.
    waiting = await chats.add(purge_in=-HOUR, answered=False)

    await chats.clean_up()

    assert await chats.conversations() == {waiting}


async def test_istek_anahtari_yirmi_dort_saat_sonra_silinir(chats: Chats) -> None:
    kept = await chats.add()
    await chats.age_keys(timedelta(hours=24, minutes=1))
    await chats.add()

    await chats.clean_up()

    assert await chats.count(idempotency_keys) == 1
    assert kept in await chats.conversations()


async def test_islenmis_olay_kaydi_doksan_gun_sonra_silinir(
    engine: AsyncEngine, chats: Chats
) -> None:
    async with engine.begin() as connection:
        for days in (91, 89):
            await connection.execute(
                insert(processed_events).values(
                    event_id=uuid.uuid4(),
                    event_type="user.registered",
                    processed_at=func.now() - timedelta(days=days),
                )
            )

    await chats.clean_up()

    assert await chats.count(processed_events) == 1
