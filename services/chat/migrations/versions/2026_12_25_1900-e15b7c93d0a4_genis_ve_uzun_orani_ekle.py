"""Görselin oranına geniş ve uzunu ekle

Revision ID: e15b7c93d0a4
Revises: c47d1e8f5a26
Create Date: 2026-12-25 19:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e15b7c93d0a4"
down_revision: str | Sequence[str] | None = "c47d1e8f5a26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_messages"
NAME = "ck_tbl_messages_image_aspect"


def _replace(condition: str) -> None:
    op.drop_constraint(op.f(NAME), TABLE, type_="check")
    op.create_check_constraint(op.f(NAME), TABLE, condition)


def upgrade() -> None:
    _replace("image_aspect IN ('square', 'landscape', 'portrait', 'wide', 'tall')")


def downgrade() -> None:
    # Geniş görsel yatay, uzun görsel dikey görünür.
    op.execute("UPDATE tbl_messages SET image_aspect = 'landscape' WHERE image_aspect = 'wide'")
    op.execute("UPDATE tbl_messages SET image_aspect = 'portrait' WHERE image_aspect = 'tall'")
    _replace("image_aspect IN ('square', 'landscape', 'portrait')")
