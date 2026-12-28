"""Engellenen isteğe o anki eşiği ekle, görsel şiddet eşiğinin kaynağını düzelt

Satırda yalnızca kademe duruyordu. Kademenin eşiği migration'la değişebildiği için eski bir
puanın eşiğe ne kadar yakın olduğu sonradan bulunamazdı.

Görsel kanalında şiddetin eşiğini bir önceki migration elle seçilmiş bir değere çekmişti, ama
kaynağı "metin ölçümünden kopyalandı" diye kalmıştı. Panel bu yazıyı yöneticiye gösterecek.

Revision ID: e91b4d6a20f7
Revises: a7c5f2e81d43
Create Date: 2026-12-28 15:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e91b4d6a20f7"
down_revision: str | Sequence[str] | None = "a7c5f2e81d43"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Kodun kendi kopyası (domain/moderation_topic.py), tests/ altındaki bir test karşılaştırır.
CHOSEN_BY_HAND = "elle seçildi, görsel ölçülmedi"
COPIED = "metin ölçümünden kopyalandı, görsel ölçülmedi"

SOURCE = sa.text(
    """
    UPDATE tbl_moderation_topics
       SET measured_with = :source
     WHERE channel = 'image_input' AND topic = 'violence'
    """
)


def upgrade() -> None:
    op.add_column(
        "tbl_moderation_blocks",
        sa.Column("threshold", sa.Numeric(precision=3, scale=2), nullable=True),
    )
    # Eski satırların eşiği bugünkü eşikle aynı: tablo açıldığından beri yalnızca görsel şiddetin
    # eşiği değişti, o konu da değişiklikten önce hiçbir görseli engellemiyordu.
    op.execute(
        """
        UPDATE tbl_moderation_blocks AS block
           SET threshold = known.threshold
          FROM tbl_moderation_thresholds AS known
         WHERE known.channel = block.channel
           AND known.topic = block.topic
           AND known.level = block.level
        """
    )
    op.alter_column("tbl_moderation_blocks", "threshold", nullable=False)
    op.create_check_constraint(
        op.f("ck_tbl_moderation_blocks_threshold"),
        "tbl_moderation_blocks",
        "threshold > 0 AND threshold <= 1",
    )
    op.execute(SOURCE.bindparams(source=CHOSEN_BY_HAND))


def downgrade() -> None:
    op.execute(SOURCE.bindparams(source=COPIED))
    op.drop_constraint(op.f("ck_tbl_moderation_blocks_threshold"), "tbl_moderation_blocks")
    op.drop_column("tbl_moderation_blocks", "threshold")
