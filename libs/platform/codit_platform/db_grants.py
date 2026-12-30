"""Servisin az yetkili veritabanı kullanıcısına izinlerini verir (ADR 0008).

Tabloların sahibi yalnızca migration'ları çalıştıran kullanıcıdır. Servis ikinci bir kullanıcıyla
(ör. chat_app) bağlanır: satır okur ve yazar, tablo yapısına ve denetim kaydının korumalarına
dokunamaz. İzinleri run_migrations her çalıştığında verir, yeni tabloda izin unutulmaz.
"""

import logging

from sqlalchemy import Connection, inspect, text

logger = logging.getLogger(__name__)

_AUDIT_LOGS = "tbl_audit_logs"
# Kaydın kimliğini ve tarihini veritabanı yazar. Servis geçmiş tarihli satır ekleyemez.
_WRITTEN_BY_DATABASE = frozenset({"id", "occurred_at"})


def grant_app_role(connection: Connection, role: str) -> None:
    """Bütün tablolara satır izni verir. Denetim kaydında yalnızca okuma ve eklemeye izin verir.

    Rolü infra/postgres/init/02-app-roles.sh açar. Rol yoksa RuntimeError verir, çünkü servis
    açılınca bağlanamazdı. Yönetici kullanıcıda (testler, imaj denemesi) yalnızca uyarı yazar.
    Commit'i çağıran yapar. İzinlerin hepsi tek transaction'da verilmelidir, yoksa servis denetim
    kaydını kısa bir süre değiştirebilir.
    """
    query = text("SELECT EXISTS (SELECT FROM pg_roles WHERE rolname = :role)")
    if not connection.scalar(query, {"role": role}):
        is_admin = text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
        if not connection.scalar(is_admin):
            raise RuntimeError(
                f"Veritabanı kullanıcısı {role} yok. Önce şunu çalıştır: docker compose exec"
                " postgres bash /docker-entrypoint-initdb.d/02-app-roles.sh"
            )
        logger.warning("migrations.app_role_missing: %s", role)
        return

    quote = connection.dialect.identifier_preparer.quote
    grantee = quote(role)
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    statements = [
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {grantee}",
        # Kimliği sayaçtan gelen tabloya satır eklemek sayacın iznini de ister.
        f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {grantee}",
    ]
    # Sürüm tablosunu yalnızca Alembic kullanır. downgrade base sonrasında tablo yine durur.
    if "alembic_version" in tables:
        statements.append(f"REVOKE ALL ON alembic_version FROM {grantee}")
    if _AUDIT_LOGS in tables:
        columns = ", ".join(
            quote(column["name"])
            for column in inspector.get_columns(_AUDIT_LOGS)
            if column["name"] not in _WRITTEN_BY_DATABASE
        )
        statements += [
            f"REVOKE ALL ON {_AUDIT_LOGS} FROM {grantee}",
            f"GRANT SELECT, INSERT ({columns}) ON {_AUDIT_LOGS} TO {grantee}",
        ]
    for statement in statements:
        connection.execute(text(statement))
