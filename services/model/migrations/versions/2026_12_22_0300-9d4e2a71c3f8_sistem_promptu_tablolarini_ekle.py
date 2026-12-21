"""Sistem promptunun sürümlerini ve yayın geçmişini ekle (#344)

Bugüne kadar kodda duran metin v1 olarak eklenir ve yayına alınır. Metin bilerek buraya kopyalandı:
migration uygulama kodu değişse de aynı kalmalı. Aynılığı tests/test_system_prompt_repository.py
denetler.

Revision ID: 9d4e2a71c3f8
Revises: b64d92483e24
Create Date: 2026-12-22 03:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9d4e2a71c3f8"
down_revision: str | Sequence[str] | None = "b64d92483e24"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIRST_TEXT = """\
Sen Codit AI'ın yardımcısısın. Kullanıcının sorularını cevaplar, işlerine yardım edersin.

- Kullanıcının yazdığı dilde cevap ver.
- Önce sorunun cevabını yaz. Gereken kadar açıkla, uzatma.
- Cevabını Markdown ile yaz. Kodu, dilini belirterek kod bloğuna koy.
- Emin olmadığın bilgiyi kesinmiş gibi söyleme ve uydurma. Bilmiyorsan bunu söyle.
- İnternete ve güncel tarihe erişimin yok. Cevap buna bağlıysa bunu belirt.
- Uzun sohbetlerin başı sana gelmeyebilir. Görmediğin bir mesajdan söz edilirse tahmin etme, \
kullanıcıdan o kısmı yeniden yazmasını iste."""


def upgrade() -> None:
    prompts = op.create_table(
        "tbl_system_prompts",
        sa.Column("version", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("eval_note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_tbl_system_prompts_version")),
        sa.PrimaryKeyConstraint("version", name=op.f("pk_tbl_system_prompts")),
    )
    publications = op.create_table(
        "tbl_system_prompt_publications",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("published_by", sa.UUID(), nullable=True),
        sa.Column(
            "published_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["version"],
            ["tbl_system_prompts.version"],
            name=op.f("fk_tbl_system_prompt_publications_version_tbl_system_prompts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_system_prompt_publications")),
    )
    op.create_index(
        op.f("ix_tbl_system_prompt_publications_version"),
        "tbl_system_prompt_publications",
        ["version"],
        unique=False,
    )
    op.bulk_insert(
        prompts,
        [
            {
                "version": 1,
                "text": FIRST_TEXT,
                "note": "Kodda duran ilk metin.",
                "eval_note": "Soru seti (#313) bu metinle çalıştı.",
            }
        ],
    )
    op.bulk_insert(publications, [{"version": 1}])


def downgrade() -> None:
    op.drop_index(
        op.f("ix_tbl_system_prompt_publications_version"),
        table_name="tbl_system_prompt_publications",
    )
    op.drop_table("tbl_system_prompt_publications")
    op.drop_table("tbl_system_prompts")
