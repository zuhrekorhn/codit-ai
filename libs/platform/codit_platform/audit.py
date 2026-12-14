"""Admin denetim kaydı (ADR 0008): kim, ne zaman, neyi neyle değiştirdi.

Kayıt, değişiklikle aynı transaction'da yazılır. Biri olmazsa öteki de olmaz. Yazılan satırı
veritabanı bir daha değiştirtmez ve sildirmez. Neyin kaydedileceğine her servis kendisi karar verir.

Kullanım:

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    audit_logs = audit_logs_table(metadata)          # servisin tables.py dosyasında

    create_audit_logs_table()                        # servisin migration'ında

    async with session.begin():
        ...                                          # değişikliği yaz
        await write_audit_log(session, audit_logs, actor_user_id=user_id, actor_roles=roles,
                              action="model.updated", target_type="model", target_id=str(model_id),
                              before={"display_name": "Eski"}, after={"display_name": "Yeni"})

before ve after'a mesaj içeriği, başlık, e-posta, parola, token ve anahtar hiç yazılmaz. Serbest
metin alanının değeri de yazılmaz, yalnızca değiştiği yazılır.
"""

import re
import uuid
from collections.abc import Collection, Mapping
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy import CheckConstraint, Column, DateTime, Index, MetaData, Table, Text, func, insert
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from codit_platform.telemetry import current_trace_id

_ACTION = re.compile(r"[a-z_]+\.[a-z_]+")
# Token'da Keycloak'ın kendi rolleri de bulunur, onlar kayda girmez (contracts/openapi/README.md).
_ROLES = frozenset({"user", "admin", "moderator"})


def audit_logs_table(metadata: MetaData) -> Table:
    """tbl_audit_logs tablosunu servisin kendi metadata'sına ekler. Sütunlar ADR 0008'de."""
    return Table(
        "tbl_audit_logs",
        metadata,
        # UUIDv7 zamana göre sıralanır. Aynı anda yazılan kayıtların sırasını da korur.
        Column("id", UUID(as_uuid=True), primary_key=True, server_default=func.uuidv7()),
        Column("occurred_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("actor_type", Text, nullable=False),
        Column("actor_user_id", UUID(as_uuid=True)),
        Column("actor_roles", ARRAY(Text), nullable=False),
        Column("action", Text, nullable=False),
        Column("target_type", Text, nullable=False),
        # Her hedefin kimliği UUID değil. Yönlendirme kuralınınki görev türünün adıdır.
        Column("target_id", Text, nullable=False),
        # none_as_null: değer yoksa JSON'daki null değil, boş sütun yazılır.
        Column("before", JSONB(none_as_null=True)),
        Column("after", JSONB(none_as_null=True)),
        Column("trace_id", Text),
        CheckConstraint("actor_type IN ('user', 'system')", name="actor_type"),
        CheckConstraint(
            "(actor_type = 'user') = (actor_user_id IS NOT NULL)", name="actor_user_id"
        ),
        Index(None, "occurred_at", "id"),
    )


def create_audit_logs_table() -> None:
    """Tabloyu ve korumalarını açar. Servisin migration'ındaki upgrade çağırır.

    Bu fonksiyon uygulanmış migration'ların parçasıdır, bu yüzden sonradan değiştirilmez.
    Tabloya sütun gerekirse audit_logs_table değişir ve her servise yeni bir migration yazılır.
    """
    op.create_table(
        "tbl_audit_logs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("actor_type", sa.Text(), nullable=False),
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
        sa.Column("actor_roles", ARRAY(sa.Text()), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=False),
        sa.Column("before", JSONB(), nullable=True),
        sa.Column("after", JSONB(), nullable=True),
        sa.Column("trace_id", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "actor_type IN ('user', 'system')", name=op.f("ck_tbl_audit_logs_actor_type")
        ),
        sa.CheckConstraint(
            "(actor_type = 'user') = (actor_user_id IS NOT NULL)",
            name=op.f("ck_tbl_audit_logs_actor_user_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_audit_logs")),
    )
    op.create_index(
        op.f("ix_tbl_audit_logs_occurred_at_id"), "tbl_audit_logs", ["occurred_at", "id"]
    )
    op.execute(
        """
        CREATE FUNCTION reject_audit_log_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION USING MESSAGE = 'tbl_audit_logs is append-only';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER tr_tbl_audit_logs_no_change BEFORE UPDATE OR DELETE ON tbl_audit_logs"
        " FOR EACH ROW EXECUTE FUNCTION reject_audit_log_change()"
    )
    # TRUNCATE satır satır çalışmaz, üstteki tetikleyiciye takılmaz.
    op.execute(
        "CREATE TRIGGER tr_tbl_audit_logs_no_truncate BEFORE TRUNCATE ON tbl_audit_logs"
        " FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_log_change()"
    )


def drop_audit_logs_table() -> None:
    """Migration'ın downgrade'i çağırır. Bütün kayıtlar silinir."""
    op.drop_table("tbl_audit_logs")
    op.execute("DROP FUNCTION reject_audit_log_change()")


def _changed(
    before: Mapping[str, Any], after: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    if one_sided := before.keys() ^ after.keys():
        raise ValueError(f"before ve after aynı alanları taşımalı, farklı: {sorted(one_sided)}")
    fields = [name for name in after if before[name] != after[name]]
    return {name: before[name] for name in fields}, {name: after[name] for name in fields}


async def write_audit_log(
    session: AsyncSession,
    table: Table,
    *,
    actor_user_id: uuid.UUID | None,
    actor_roles: Collection[str],
    action: str,
    target_type: str,
    target_id: str,
    before: Mapping[str, Any] | None = None,
    after: Mapping[str, Any] | None = None,
) -> bool:
    """Kaydı çağıranın transaction'ına yazar. Commit'i değişikliği yazan kod yapar.

    actor_user_id yalnızca zamanlanmış işte None olur, o zaman işlemi sistem yapmış sayılır.
    Yeni kayıtta before, silmede after verilmez. İkisi de verilirse yalnızca değişen alanlar
    yazılır. Hiçbiri değişmediyse satır yazılmaz ve False döner.
    Değerler JSON'a hazır olmalıdır: UUID ve tarih önce yazıya çevrilir.
    """
    if not _ACTION.fullmatch(action):
        raise ValueError(f"action <konu>.<fiil> biçiminde olmalı, gelen: {action!r}")
    if before is not None and after is not None:
        before, after = _changed(before, after)
        if not after:
            return False
    await session.execute(
        insert(table).values(
            actor_type="system" if actor_user_id is None else "user",
            actor_user_id=actor_user_id,
            actor_roles=sorted(_ROLES.intersection(actor_roles)),
            action=action,
            target_type=target_type,
            target_id=target_id,
            before=before,
            after=after,
            trace_id=current_trace_id(),
        )
    )
    return True
