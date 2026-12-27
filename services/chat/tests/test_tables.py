"""Sohbet ve mesaj tablolarının kuralları: veritabanı bozuk kaydı kendisi reddediyor mu?

Kurallar services/chat/SCHEMA.md dosyasında. Testler migration'ları gerçek
PostgreSQL'e uygular, yani tables.py'yi değil canlıda çalışacak şemayı dener.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, insert, select, update
from sqlalchemy.exc import IntegrityError

from chat_service.adapters.tables import (
    conversations,
    data_keys,
    idempotency_keys,
    message_contents,
    message_ratings,
    message_reports,
    messages,
)

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"
NOW = datetime(2026, 12, 14, 9, tzinfo=UTC)
ANSWER = {
    "role": "assistant",
    "status": "pending",
    "selection_mode": "auto",
    "classifier_version": "none",
}
FAILED = ANSWER | {"status": "failed", "error_code": "timeout"}


@pytest.fixture
def connection(monkeypatch: pytest.MonkeyPatch, empty_database_url: str) -> Iterator[Connection]:
    monkeypatch.setenv("CHAT_DATABASE_URL", empty_database_url)
    command.upgrade(Config(toml_file=PYPROJECT), "head")
    engine = create_engine(empty_database_url)
    with engine.connect() as connection:
        _add_data_key(connection, "k1")
        yield connection
    engine.dispose()


def _add_data_key(connection: Connection, key_id: str, **changes: Any) -> None:
    values = {"id": key_id, "wrapped_key": b"x", "master_key_id": "mk1", "status": "active"}
    connection.execute(insert(data_keys).values(values | changes))


def _add_conversation(connection: Connection, **changes: Any) -> uuid.UUID:
    conversation_id = uuid.uuid4()
    values = {
        "id": conversation_id,
        "workspace_id": uuid.uuid4(),
        "created_by": uuid.uuid4(),
        "title_encrypted": b"sifreli",
        "title_key_id": "k1",
    }
    connection.execute(insert(conversations).values(values | changes))
    return conversation_id


def _add_message(connection: Connection, conversation_id: uuid.UUID, **changes: Any) -> uuid.UUID:
    message_id = uuid.uuid4()
    values = {
        "id": message_id,
        "conversation_id": conversation_id,
        "seq": 1,
        "role": "user",
        "status": "completed",
    }
    connection.execute(insert(messages).values(values | changes))
    return message_id


def test_sohbet_soru_ve_cevapla_kaydedilir(connection: Connection) -> None:
    conversation_id = _add_conversation(connection)
    question = _add_message(connection, conversation_id)
    _add_message(connection, conversation_id, **ANSWER)
    connection.execute(
        insert(message_contents).values(message_id=question, body_encrypted=b"x", key_id="k1")
    )

    conversation = connection.execute(select(conversations)).one()
    assert conversation.selection_mode == "auto"
    assert connection.scalars(select(messages.c.variant)).all() == [1, 1]


@pytest.mark.parametrize(
    "changes",
    [
        {"selection_mode": "manual", "selected_model_id": uuid.uuid4()},
        # Üye olan misafirin sohbeti: iki sahip alanı da dolu kalır.
        {"trial_session_id": uuid.uuid4()},
        {"deleted_at": NOW, "purge_after": NOW},
    ],
)
def test_gecerli_sohbet_kabul_edilir(connection: Connection, changes: dict[str, Any]) -> None:
    _add_conversation(connection, **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "streaming", "cancel_requested_at": NOW},
        {"status": "completed", "finish_reason": "stop", "input_tokens": 0, "output_tokens": 5},
        {"status": "completed", "finish_reason": "length"},
        {"status": "completed", "finish_reason": "content_filter"},
        {"status": "cancelled", "finish_reason": "cancelled"},
        {"status": "failed", "error_code": "interrupted"},
        {"selection_mode": "manual", "requested_model_id": uuid.uuid4()},
        {"selection_mode": "trial"},
    ],
)
def test_gecerli_cevap_kabul_edilir(connection: Connection, changes: dict[str, Any]) -> None:
    _add_message(connection, _add_conversation(connection), **ANSWER | changes)


def test_misafirin_sohbeti_calisma_alani_olmadan_kaydedilir(connection: Connection) -> None:
    _add_conversation(connection, workspace_id=None, created_by=None, trial_session_id=uuid.uuid4())

    assert connection.execute(select(conversations.c.workspace_id)).scalar_one() is None


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        ({"workspace_id": None, "created_by": None}, "ck_tbl_conversations_owner"),
        ({"created_by": None}, "ck_tbl_conversations_created_by"),
        ({"deleted_at": NOW}, "ck_tbl_conversations_purge_after"),
        ({"purge_after": NOW}, "ck_tbl_conversations_purge_after"),
        ({"selection_mode": "trial"}, "ck_tbl_conversations_selection_mode"),
        ({"selection_mode": "manual"}, "ck_tbl_conversations_selected_model"),
        ({"selected_model_id": uuid.uuid4()}, "ck_tbl_conversations_selected_model"),
    ],
)
def test_bozuk_sohbet_reddedilir(
    connection: Connection, changes: dict[str, Any], rule: str
) -> None:
    with pytest.raises(IntegrityError, match=rule):
        _add_conversation(connection, **changes)


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        ({"role": "system"}, "ck_tbl_messages_role"),
        (ANSWER | {"status": "silindi"}, "ck_tbl_messages_status"),
        (ANSWER | {"finish_reason": "bitti"}, "ck_tbl_messages_finish_reason"),
        (ANSWER | {"selection_mode": "baska"}, "ck_tbl_messages_selection_mode"),
        ({"status": "pending"}, "ck_tbl_messages_user_status"),
        ({"variant": 2}, "ck_tbl_messages_user_variant"),
        ({"selection_mode": "auto"}, "ck_tbl_messages_assistant_selection"),
        ({"classifier_version": "none"}, "ck_tbl_messages_assistant_selection"),
        (ANSWER | {"selection_mode": None}, "ck_tbl_messages_assistant_selection"),
        (ANSWER | {"classifier_version": None}, "ck_tbl_messages_assistant_selection"),
        (ANSWER | {"selection_mode": "manual"}, "ck_tbl_messages_requested_model"),
        (ANSWER | {"requested_model_id": uuid.uuid4()}, "ck_tbl_messages_requested_model"),
        ({"requested_model_id": uuid.uuid4()}, "ck_tbl_messages_requested_model"),
        (ANSWER | {"status": "failed"}, "ck_tbl_messages_error_code"),
        (ANSWER | {"error_code": "timeout"}, "ck_tbl_messages_error_code"),
        (ANSWER | {"input_tokens": -1}, "ck_tbl_messages_tokens_not_negative"),
        (ANSWER | {"output_tokens": -1}, "ck_tbl_messages_tokens_not_negative"),
    ],
)
def test_bozuk_mesaj_reddedilir(connection: Connection, changes: dict[str, Any], rule: str) -> None:
    conversation_id = _add_conversation(connection)

    with pytest.raises(IntegrityError, match=rule):
        _add_message(connection, conversation_id, **changes)


def test_yeniden_uretilen_cevap_ayni_sirada_yeni_surumdur(connection: Connection) -> None:
    conversation_id = _add_conversation(connection)
    _add_message(connection, conversation_id, **FAILED)
    _add_message(connection, conversation_id, **ANSWER, variant=2)

    with pytest.raises(IntegrityError, match="uq_tbl_messages_conversation_id_seq_role_variant"):
        _add_message(connection, conversation_id, **FAILED, variant=2)


@pytest.mark.parametrize("status", ["pending", "streaming"])
def test_bir_sohbette_ayni_anda_tek_cevap_akar(connection: Connection, status: str) -> None:
    conversation_id = _add_conversation(connection)
    _add_message(connection, conversation_id, **ANSWER | {"status": status})

    with pytest.raises(IntegrityError, match="uq_tbl_messages_open_answer"):
        _add_message(connection, conversation_id, **ANSWER, seq=2)


def test_cevap_bitince_ve_baska_sohbette_yeni_cevap_akabilir(connection: Connection) -> None:
    conversation_id = _add_conversation(connection)
    answer = _add_message(connection, conversation_id, **ANSWER)
    _add_message(connection, _add_conversation(connection), **ANSWER)
    connection.execute(update(messages).where(messages.c.id == answer).values(status="completed"))

    _add_message(connection, conversation_id, **ANSWER, seq=2)

    assert len(connection.execute(select(messages)).all()) == 3


def test_mesaj_olmayan_sohbete_yazilamaz(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="fk_tbl_messages_conversation_id"):
        _add_message(connection, uuid.uuid4())


def test_mesajin_tek_icerigi_olur(connection: Connection) -> None:
    message_id = _add_message(connection, _add_conversation(connection))
    content = insert(message_contents).values(
        message_id=message_id, body_encrypted=b"x", key_id="k1"
    )
    connection.execute(content)

    with pytest.raises(IntegrityError, match="pk_tbl_message_contents"):
        connection.execute(content)


def test_icerik_olmayan_mesaja_yazilamaz(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="fk_tbl_message_contents_message_id"):
        connection.execute(
            insert(message_contents).values(
                message_id=uuid.uuid4(), body_encrypted=b"x", key_id="k1"
            )
        )


def test_taninmayan_begeni_reddedilir(connection: Connection) -> None:
    message_id = _add_message(connection, _add_conversation(connection), **ANSWER)

    with pytest.raises(IntegrityError, match="ck_tbl_message_ratings_rating"):
        connection.execute(insert(message_ratings).values(message_id=message_id, rating="harika"))


def test_taninmayan_neden_ve_anahtarsiz_not_reddedilir(connection: Connection) -> None:
    message_id = _add_message(connection, _add_conversation(connection), **ANSWER)
    add = insert(message_reports)

    with (
        pytest.raises(IntegrityError, match="ck_tbl_message_reports_reason"),
        connection.begin_nested(),
    ):
        connection.execute(add.values(message_id=message_id, reason="sevmedim"))
    with pytest.raises(IntegrityError, match="ck_tbl_message_reports_note"):
        connection.execute(add.values(message_id=message_id, reason="other", note_encrypted=b"x"))


def test_istek_anahtari_yalnizca_kendi_alaninda_tektir(connection: Connection) -> None:
    key, workspace_id = uuid.uuid4(), uuid.uuid4()
    values = {
        "key": key,
        "request_hash_encrypted": b"x",
        "key_id": "k1",
        "message_id": uuid.uuid4(),
    }
    connection.execute(insert(idempotency_keys).values(**values, scope_id=workspace_id))
    connection.execute(insert(idempotency_keys).values(**values, scope_id=uuid.uuid4()))

    with pytest.raises(IntegrityError, match="pk_tbl_idempotency_keys"):
        connection.execute(insert(idempotency_keys).values(**values, scope_id=workspace_id))


def test_istek_hashi_olmayan_veri_anahtarini_gosteremez(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="fk_tbl_idempotency_keys_key_id"):
        connection.execute(
            insert(idempotency_keys).values(
                scope_id=uuid.uuid4(),
                key=uuid.uuid4(),
                request_hash_encrypted=b"x",
                key_id="yok",
                message_id=uuid.uuid4(),
            )
        )


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        ({}, "uq_tbl_data_keys_active"),
        ({"status": "silindi"}, "ck_tbl_data_keys_status"),
        ({"status": "retired"}, "ck_tbl_data_keys_retired_at"),
        ({"retired_at": NOW}, "ck_tbl_data_keys_retired_at"),
    ],
)
def test_bozuk_veri_anahtari_reddedilir(
    connection: Connection, changes: dict[str, Any], rule: str
) -> None:
    with pytest.raises(IntegrityError, match=rule):
        _add_data_key(connection, "k2", **changes)


def test_emekli_anahtar_sayisinda_sinir_yok(connection: Connection) -> None:
    for key_id in ("k2", "k3"):
        _add_data_key(connection, key_id, status="retired", retired_at=NOW)


def test_olmayan_anahtarla_sifrelenmis_kayit_yazilamaz(connection: Connection) -> None:
    message_id = _add_message(connection, _add_conversation(connection))
    content = insert(message_contents).values(
        message_id=message_id, body_encrypted=b"x", key_id="yok"
    )

    with pytest.raises(IntegrityError, match="fk_tbl_message_contents_key_id"):
        connection.execute(content)
