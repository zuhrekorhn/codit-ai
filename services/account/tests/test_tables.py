"""Profil tablolarının kuralları: veritabanı bozuk kaydı kendisi reddediyor mu?

Kurallar services/account/SCHEMA.md dosyasında. Testler migration'ları gerçek
PostgreSQL'e uygular, yani tables.py'yi değil canlıda çalışacak şemayı dener.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, insert, select
from sqlalchemy.exc import IntegrityError

from account_service.adapters.tables import (
    consents,
    trial_messages,
    trial_sessions,
    users,
    workspace_members,
    workspaces,
)

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


@pytest.fixture
def connection(monkeypatch: pytest.MonkeyPatch, empty_database_url: str) -> Iterator[Connection]:
    monkeypatch.setenv("ACCOUNT_DATABASE_URL", empty_database_url)
    command.upgrade(Config(toml_file=PYPROJECT), "head")
    engine = create_engine(empty_database_url)
    with engine.connect() as connection:
        yield connection
    engine.dispose()


def _add_user(connection: Connection, sub: str = "kc-1") -> uuid.UUID:
    user_id = uuid.uuid4()
    connection.execute(insert(users).values(id=user_id, keycloak_sub=sub, display_name="Ayşe"))
    return user_id


def _add_workspace(
    connection: Connection, created_by: uuid.UUID, kind: str = "personal"
) -> uuid.UUID:
    workspace_id = uuid.uuid4()
    connection.execute(
        insert(workspaces).values(
            id=workspace_id, name="Ayşe'nin alanı", kind=kind, created_by=created_by
        )
    )
    return workspace_id


def _add_member(
    connection: Connection, workspace_id: uuid.UUID, user_id: uuid.UUID, role: str = "owner"
) -> None:
    connection.execute(
        insert(workspace_members).values(workspace_id=workspace_id, user_id=user_id, role=role)
    )


def test_yeni_hesabin_zamanlari_dolar_ve_hesap_aciktir(connection: Connection) -> None:
    _add_user(connection)

    row = connection.execute(select(users)).one()
    assert row.created_at.tzinfo is not None
    assert row.updated_at == row.created_at
    assert row.deleted_at is None


def test_ayni_kisiye_ikinci_profil_acilamaz(connection: Connection) -> None:
    _add_user(connection, sub="kc-1")

    with pytest.raises(IntegrityError, match="uq_tbl_users_keycloak_sub"):
        _add_user(connection, sub="kc-1")


def test_kullanicinin_tek_kisisel_alani_olur(connection: Connection) -> None:
    user_id = _add_user(connection)
    _add_workspace(connection, user_id)

    with pytest.raises(IntegrityError, match="uq_tbl_workspaces_personal"):
        _add_workspace(connection, user_id)


def test_kullanici_birden_fazla_ekip_alani_acabilir(connection: Connection) -> None:
    user_id = _add_user(connection)

    for kind in ("personal", "team", "team"):
        _add_workspace(connection, user_id, kind=kind)

    assert len(connection.execute(select(workspaces)).all()) == 3


def test_bilinmeyen_alan_turu_reddedilir(connection: Connection) -> None:
    user_id = _add_user(connection)

    with pytest.raises(IntegrityError, match="ck_tbl_workspaces_kind"):
        _add_workspace(connection, user_id, kind="guest")


def test_alan_var_olmayan_kullaniciya_acilamaz(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="fk_tbl_workspaces_created_by"):
        _add_workspace(connection, uuid.uuid4())


def test_ayni_kisi_ayni_alana_iki_kez_eklenemez(connection: Connection) -> None:
    user_id = _add_user(connection)
    workspace_id = _add_workspace(connection, user_id)
    _add_member(connection, workspace_id, user_id)

    with pytest.raises(IntegrityError, match="pk_tbl_workspace_members"):
        _add_member(connection, workspace_id, user_id, role="member")


def test_bilinmeyen_uyelik_rolu_reddedilir(connection: Connection) -> None:
    user_id = _add_user(connection)
    workspace_id = _add_workspace(connection, user_id)

    with pytest.raises(IntegrityError, match="ck_tbl_workspace_members_role"):
        _add_member(connection, workspace_id, user_id, role="admin")


def _add_consent(connection: Connection, user_id: uuid.UUID, consent_type: str = "terms") -> None:
    connection.execute(
        insert(consents).values(
            id=uuid.uuid4(),
            user_id=user_id,
            consent_type=consent_type,
            document_version="v1",
            granted=True,
        )
    )


def test_bilinmeyen_onay_turu_reddedilir(connection: Connection) -> None:
    user_id = _add_user(connection)

    with pytest.raises(IntegrityError, match="ck_tbl_consents_consent_type"):
        _add_consent(connection, user_id, consent_type="cookies")


def test_onay_var_olmayan_kullaniciya_yazilamaz(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="fk_tbl_consents_user_id"):
        _add_consent(connection, uuid.uuid4())


def _add_trial(connection: Connection, user_id: uuid.UUID | None = None, **other: object) -> None:
    connection.execute(
        insert(trial_sessions).values(
            id=uuid.uuid4(), ip_hash="ip", device_hash="cihaz", user_id=user_id, **other
        )
    )


def test_hesaba_baglanan_oturumun_zamani_da_dolu_olmali(connection: Connection) -> None:
    user_id = _add_user(connection)

    with pytest.raises(IntegrityError, match="ck_tbl_trial_sessions_claim"):
        _add_trial(connection, user_id)


def test_ayni_mesaj_kimligi_iki_hak_kullanamaz(connection: Connection) -> None:
    _add_trial(connection)
    session_id = connection.execute(select(trial_sessions.c.id)).scalar_one()
    message = insert(trial_messages).values(message_id=uuid.uuid4(), trial_session_id=session_id)
    connection.execute(message)

    with pytest.raises(IntegrityError, match="pk_tbl_trial_messages"):
        connection.execute(message)
