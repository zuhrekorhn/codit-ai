"""chat'teki sohbet kayıtları ve yeniden yayınlanan silme olayı (adapters/purged_conversations.py),
gerçek PostgreSQL ile."""

import json
import uuid
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.purged_conversations import SqlConversationRecords
from chat_service.adapters.tables import outbox
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Member
from chat_service.ports.media_conversations import MediaConversation

pytestmark = pytest.mark.anyio

EVENTS = Path(__file__).parents[3] / "contracts" / "events"


async def _conversation(
    engine: AsyncEngine, cipher: DataKeyCipher, workspace_id: uuid.UUID
) -> uuid.UUID:
    conversation_id = uuid.uuid4()
    await SqlConversationRepository(engine, cipher).start(
        NewConversation(
            conversation_id,
            Member(workspace_id, uuid.uuid4()),
            "Başlık",
            ModelPreference("auto", None),
        ),
        NewTurn(
            1,
            uuid.uuid4(),
            (TextPart("Soru"),),
            uuid.uuid4(),
            Selection("auto", None, uuid.uuid4(), None, None, "none"),
        ),
        RequestKey(uuid.uuid4(), "hash"),
    )
    return conversation_id


async def test_duran_sohbetler_bulunur_alan_da_tutmali(
    engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    workspace_id = uuid.uuid4()
    kept = MediaConversation(await _conversation(engine, cipher, workspace_id), workspace_id)
    other_workspace = MediaConversation(kept.conversation_id, uuid.uuid4())
    gone = MediaConversation(uuid.uuid4(), workspace_id)

    found = await SqlConversationRecords(engine).existing([kept, other_workspace, gone])

    assert found == {kept}


async def test_yeniden_yayinlanan_olay_sozlesmeye_uyar(engine: AsyncEngine) -> None:
    gone = [MediaConversation(uuid.uuid4(), uuid.uuid4()) for _ in range(2)]

    await SqlConversationRecords(engine).republish(gone)

    async with engine.connect() as connection:
        query = select(outbox.c.event_type, outbox.c.payload)
        rows = (await connection.execute(query)).all()
    schema = json.loads((EVENTS / "conversation.purged.v1.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(
        schema["properties"]["payload"], format_checker=Draft202012Validator.FORMAT_CHECKER
    )
    for row in rows:
        validator.validate(row.payload)
    assert {row.event_type for row in rows} == {"conversation.purged"}
    assert sorted(row.payload["conversation_id"] for row in rows) == sorted(
        str(item.conversation_id) for item in gone
    )
