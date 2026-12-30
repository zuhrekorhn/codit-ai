"""Servislerin az yetkili veritabanı kullanıcısının yetkilerini her serviste dener (ADR 0008).

Tabloların sahibi yalnızca migrate adımının kullandığı kullanıcıdır. Servis satır okur ve yazar,
tablo yapısına dokunamaz. Denetim kaydında yalnızca okur ve ekler.
"""

from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError

SERVICES = sorted(
    path.parent.name for path in (Path(__file__).parents[2] / "services").glob("*/migrations")
)
# usage'da yöneticinin değiştirdiği bir şey yok, denetim tablosu da yok.
AUDITED = [name for name in SERVICES if name != "usage"]
ROWS = {"SELECT", "INSERT", "UPDATE", "DELETE"}

INSERT = (
    "INSERT INTO tbl_audit_logs (actor_type, actor_roles, action, target_type, target_id{})"
    " VALUES ('system', '{{}}', 'model.updated', 'model', '1'{})"
)
FORBIDDEN = {
    "değiştirme": "UPDATE tbl_audit_logs SET action = 'model.hidden'",
    "silme": "DELETE FROM tbl_audit_logs",
    "boşaltma": "TRUNCATE tbl_audit_logs",
    "tetikleyiciyi kapatma": "ALTER TABLE tbl_audit_logs DISABLE TRIGGER ALL",
    "tabloyu silme": "DROP TABLE tbl_audit_logs",
    "korumayı değiştirme": "CREATE OR REPLACE FUNCTION reject_audit_log_change()"
    " RETURNS trigger LANGUAGE plpgsql AS 'BEGIN RETURN NULL; END'",
    "tetikleyicileri atlama": "SET session_replication_role = 'replica'",
    "geçmiş tarihli satır": INSERT.format(", occurred_at", ", '2020-01-01'"),
    "kimliği seçilmiş satır": INSERT.format(", id", ", uuidv7()"),
}


def _privileges(engine: Engine) -> dict[str, set[str]]:
    """Her tabloda sahip olunan yetkiler. Hiç yetkisi olmayan tablo da listede görünür."""
    query = text(
        "SELECT c.relname, p.name, has_table_privilege(c.oid, p.name)"
        " FROM pg_class c CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE',"
        " 'TRUNCATE', 'REFERENCES', 'TRIGGER', 'MAINTAIN']) p(name)"
        " WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm')"
    )
    found: dict[str, set[str]] = {}
    with engine.connect() as connection:
        for table, privilege, granted in connection.execute(query):
            found.setdefault(table, set()).update({privilege} if granted else set())
    return found


def _sqlstate(engine: Engine, statement: str) -> str | None:
    """Komutun hata kodu. Komut çalışırsa None."""
    try:
        with engine.connect() as connection:
            connection.execute(text(statement))
    except DBAPIError as error:
        return getattr(error.orig, "sqlstate", "")
    return None


def test_servisler_bulunur() -> None:
    # glob boş dönerse aşağıdaki testler hiç çalışmadan geçerdi.
    assert {"chat", "media-jobs", "usage"} <= set(SERVICES)


@pytest.mark.parametrize("service", SERVICES)
def test_servis_tablolarda_yalnizca_satirlara_dokunur(
    migrate_for_app: Callable[[str], str], service: str
) -> None:
    engine = create_engine(migrate_for_app(service))
    privileges = _privileges(engine)
    with engine.connect() as connection:
        closed_sequences = connection.scalars(
            text(
                "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                " AND CASE WHEN relkind = 'S'"
                " THEN NOT has_sequence_privilege(oid, 'USAGE') ELSE false END"
            )
        ).all()
    engine.dispose()

    # Sürüm tablosunu yalnızca Alembic okur ve yazar.
    assert privileges.pop("alembic_version") == set()
    if service in AUDITED:
        # INSERT sütun sütun verildiği için tablonun tamamında görünmez.
        assert privileges.pop("tbl_audit_logs") == {"SELECT"}
    assert privileges
    assert {table: found for table, found in privileges.items() if found != ROWS} == {}
    assert closed_sequences == []


@pytest.mark.parametrize("service", AUDITED)
def test_servis_denetim_kaydina_ekler_ama_onu_bozamaz(
    migrate_for_app: Callable[[str], str], service: str
) -> None:
    engine = create_engine(migrate_for_app(service))
    with engine.begin() as connection:
        connection.execute(text(INSERT.format("", "")))

    states = {name: _sqlstate(engine, statement) for name, statement in FORBIDDEN.items()}
    engine.dispose()

    # 42501: insufficient_privilege. Tetikleyicinin değil, yetkinin durdurduğunu gösterir.
    # Fonksiyonu değiştirmede de önce şemada bir şey oluşturma yetkisine bakılır.
    assert states == dict.fromkeys(FORBIDDEN, "42501")
