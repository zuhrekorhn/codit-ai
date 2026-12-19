"""Kredi defteri tablolarını ekle

Revision ID: f7085c6acdb7
Revises:
Create Date: 2026-12-19 09:52:44.828730+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from codit_platform.audit import create_audit_logs_table, drop_audit_logs_table

revision: str = "f7085c6acdb7"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEDGER_TABLES = ("tbl_credit_grants", "tbl_credit_transactions")


def upgrade() -> None:
    create_audit_logs_table()
    op.create_table(
        "tbl_credit_grants",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("source_ref", sa.UUID(), nullable=True),
        sa.Column("amount_millicredits", sa.BigInteger(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "granted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "source = 'adjustment' OR source_ref IS NOT NULL",
            name=op.f("ck_tbl_credit_grants_source_ref"),
        ),
        sa.CheckConstraint(
            "source IN ('subscription', 'pack', 'trial', 'adjustment')",
            name=op.f("ck_tbl_credit_grants_source"),
        ),
        sa.CheckConstraint(
            "amount_millicredits > 0", name=op.f("ck_tbl_credit_grants_amount_millicredits")
        ),
        sa.CheckConstraint("expires_at > granted_at", name=op.f("ck_tbl_credit_grants_expires_at")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_credit_grants")),
        sa.UniqueConstraint(
            "id", "workspace_id", name=op.f("uq_tbl_credit_grants_id_workspace_id")
        ),
        sa.UniqueConstraint(
            "source", "source_ref", name=op.f("uq_tbl_credit_grants_source_source_ref")
        ),
    )
    op.create_index(
        op.f("ix_tbl_credit_grants_workspace_id_expires_at"),
        "tbl_credit_grants",
        ["workspace_id", "expires_at"],
        unique=False,
    )
    op.create_table(
        "tbl_credit_reservations",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("ref_id", sa.UUID(), nullable=False),
        sa.Column("is_free", sa.Boolean(), nullable=False),
        sa.Column("estimated_millicredits", sa.BigInteger(), nullable=False),
        sa.Column("actual_millicredits", sa.BigInteger(), nullable=True),
        sa.Column("uncovered_millicredits", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'open') = (closed_at IS NULL)",
            name=op.f("ck_tbl_credit_reservations_closed_at"),
        ),
        sa.CheckConstraint(
            "num_nonnulls(actual_millicredits, uncovered_millicredits)"
            " = CASE WHEN status = 'settled' THEN 2 ELSE 0 END",
            name=op.f("ck_tbl_credit_reservations_settled"),
        ),
        sa.CheckConstraint(
            "source IN ('chat', 'media')", name=op.f("ck_tbl_credit_reservations_source")
        ),
        sa.CheckConstraint(
            "status IN ('open', 'settled', 'cancelled', 'expired')",
            name=op.f("ck_tbl_credit_reservations_status"),
        ),
        sa.CheckConstraint(
            "estimated_millicredits >= 0 AND actual_millicredits >= 0"
            " AND uncovered_millicredits >= 0",
            name=op.f("ck_tbl_credit_reservations_not_negative"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_tbl_credit_reservations_expires_at")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_credit_reservations")),
        sa.UniqueConstraint(
            "id", "workspace_id", name=op.f("uq_tbl_credit_reservations_id_workspace_id")
        ),
        sa.UniqueConstraint(
            "source", "ref_id", name=op.f("uq_tbl_credit_reservations_source_ref_id")
        ),
    )
    op.create_index(
        "ix_tbl_credit_reservations_expires_at_open",
        "tbl_credit_reservations",
        ["expires_at"],
        unique=False,
        postgresql_where=sa.text("status = 'open'"),
    )
    op.create_index(
        "ix_tbl_credit_reservations_workspace_id_open",
        "tbl_credit_reservations",
        ["workspace_id"],
        unique=False,
        postgresql_where=sa.text("status = 'open'"),
    )
    op.create_table(
        "tbl_deleted_accounts",
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "deleted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_tbl_deleted_accounts")),
    )
    op.create_table(
        "tbl_credit_transactions",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("grant_id", sa.UUID(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("amount_millicredits", sa.BigInteger(), nullable=False),
        sa.Column("reservation_id", sa.UUID(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(type = 'spend') = (reservation_id IS NOT NULL)",
            name=op.f("ck_tbl_credit_transactions_reservation_id"),
        ),
        sa.CheckConstraint(
            "type IN ('spend', 'expire', 'revoke')", name=op.f("ck_tbl_credit_transactions_type")
        ),
        sa.CheckConstraint(
            "amount_millicredits < 0", name=op.f("ck_tbl_credit_transactions_amount_millicredits")
        ),
        sa.ForeignKeyConstraint(
            ["grant_id", "workspace_id"],
            ["tbl_credit_grants.id", "tbl_credit_grants.workspace_id"],
            name="fk_tbl_credit_transactions_grant",
        ),
        sa.ForeignKeyConstraint(
            ["reservation_id", "workspace_id"],
            ["tbl_credit_reservations.id", "tbl_credit_reservations.workspace_id"],
            name="fk_tbl_credit_transactions_reservation",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_credit_transactions")),
    )
    op.create_index(
        op.f("ix_tbl_credit_transactions_grant_id"),
        "tbl_credit_transactions",
        ["grant_id"],
        unique=False,
        postgresql_include=["amount_millicredits"],
    )
    op.create_index(
        op.f("ix_tbl_credit_transactions_workspace_id_created_at_id"),
        "tbl_credit_transactions",
        ["workspace_id", "created_at", "id"],
        unique=False,
    )
    op.create_index(
        "uq_tbl_credit_transactions_grant_id_expire",
        "tbl_credit_transactions",
        ["grant_id"],
        unique=True,
        postgresql_where=sa.text("type = 'expire'"),
    )
    op.create_index(
        "uq_tbl_credit_transactions_reservation_id_grant_id_spend",
        "tbl_credit_transactions",
        ["reservation_id", "grant_id"],
        unique=True,
        postgresql_where=sa.text("type = 'spend'"),
    )
    op.create_table(
        "tbl_idempotency_keys",
        sa.Column("scope_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.UUID(), nullable=False),
        sa.Column("request_hash", sa.LargeBinary(), nullable=False),
        sa.Column("grant_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["grant_id"],
            ["tbl_credit_grants.id"],
            name=op.f("fk_tbl_idempotency_keys_grant_id_tbl_credit_grants"),
        ),
        sa.PrimaryKeyConstraint("scope_id", "key", name=op.f("pk_tbl_idempotency_keys")),
    )
    _protect_ledger()


def _protect_ledger() -> None:
    """Defter satırını veritabanı değiştirtmez ve sildirmez.

    Tek istisna notun silinmesidir. Not kişisel veri taşıyabilir, hesap silinince boşaltılır.
    """
    op.execute(
        """
        CREATE FUNCTION reject_ledger_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF OLD.note IS NOT NULL AND NEW.note IS NULL
                    AND to_jsonb(NEW) - 'note' = to_jsonb(OLD) - 'note'
                THEN
                    RETURN NEW;
                END IF;
            END IF;
            RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ' is append-only';
        END
        $$
        """
    )
    for table in LEDGER_TABLES:
        op.execute(
            f"CREATE TRIGGER tr_{table}_no_change BEFORE UPDATE OR DELETE ON {table}"
            " FOR EACH ROW EXECUTE FUNCTION reject_ledger_change()"
        )
        # TRUNCATE satır satır çalışmaz, üstteki tetikleyiciye takılmaz.
        op.execute(
            f"CREATE TRIGGER tr_{table}_no_truncate BEFORE TRUNCATE ON {table}"
            " FOR EACH STATEMENT EXECUTE FUNCTION reject_ledger_change()"
        )


def downgrade() -> None:
    op.drop_table("tbl_idempotency_keys")
    op.drop_table("tbl_credit_transactions")
    op.drop_table("tbl_deleted_accounts")
    op.drop_table("tbl_credit_reservations")
    op.drop_table("tbl_credit_grants")
    op.execute("DROP FUNCTION reject_ledger_change()")
    drop_audit_logs_table()
