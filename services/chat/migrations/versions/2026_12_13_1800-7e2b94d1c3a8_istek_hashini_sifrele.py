"""İsteğin hash'ini şifreli sakla

Revision ID: 7e2b94d1c3a8
Revises: c41d7a90b2e6
Create Date: 2026-12-13 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7e2b94d1c3a8"
down_revision: str | Sequence[str] | None = "c41d7a90b2e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Migration'ın ana anahtarı yok, eski hash'leri şifreleyemez. Satırlar yalnızca 24 saat
    # gerekli olduğu için silinir. Sohbetlere ve mesajlara dokunulmaz.
    op.execute("DELETE FROM tbl_idempotency_keys")
    op.drop_column("tbl_idempotency_keys", "request_hash")
    op.add_column(
        "tbl_idempotency_keys",
        sa.Column("request_hash_encrypted", sa.LargeBinary(), nullable=False),
    )
    op.add_column("tbl_idempotency_keys", sa.Column("key_id", sa.Text(), nullable=False))
    op.create_foreign_key(
        op.f("fk_tbl_idempotency_keys_key_id_tbl_data_keys"),
        "tbl_idempotency_keys",
        "tbl_data_keys",
        ["key_id"],
        ["id"],
    )


def downgrade() -> None:
    op.execute("DELETE FROM tbl_idempotency_keys")
    op.drop_constraint(
        op.f("fk_tbl_idempotency_keys_key_id_tbl_data_keys"),
        "tbl_idempotency_keys",
        type_="foreignkey",
    )
    op.drop_column("tbl_idempotency_keys", "key_id")
    op.drop_column("tbl_idempotency_keys", "request_hash_encrypted")
    op.add_column("tbl_idempotency_keys", sa.Column("request_hash", sa.Text(), nullable=False))
