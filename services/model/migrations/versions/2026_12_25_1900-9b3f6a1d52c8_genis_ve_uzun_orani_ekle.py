"""Boyut tablosuna geniş ve uzun oranı ekle

Revision ID: 9b3f6a1d52c8
Revises: 5e0c8b7d41f9
Create Date: 2026-12-25 19:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "9b3f6a1d52c8"
down_revision: str | Sequence[str] | None = "5e0c8b7d41f9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_model_image_options"
OLD = {
    "aspect": "aspect IN ('square', 'landscape', 'portrait')",
    "shape": (
        "(aspect = 'square' AND width > 0 AND width = height)"
        " OR (aspect = 'landscape' AND height > 0 AND width > height)"
        " OR (aspect = 'portrait' AND width > 0 AND width < height)"
    ),
}
NEW = {
    "aspect": "aspect IN ('square', 'landscape', 'portrait', 'wide', 'tall')",
    "shape": (
        f"{OLD['shape']}"
        " OR (aspect = 'wide' AND height > 0 AND width >= height * 2)"
        " OR (aspect = 'tall' AND width > 0 AND height >= width * 2)"
    ),
}


def _replace(checks: dict[str, str]) -> None:
    for name, condition in checks.items():
        op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, type_="check")
        op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, condition)


def upgrade() -> None:
    # İki oran isteğe bağlıdır. Var olan modellerde satırları yoktur, yönetici panelden ekler.
    _replace(NEW)


def downgrade() -> None:
    op.execute("DELETE FROM tbl_model_image_options WHERE aspect IN ('wide', 'tall')")
    _replace(OLD)
