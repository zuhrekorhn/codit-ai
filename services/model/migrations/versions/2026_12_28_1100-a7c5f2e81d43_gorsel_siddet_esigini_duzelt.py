"""Yüklenen görselde şiddet eşiğini düzelt

Sağlayıcı illicit kategorilerini yalnızca metne uyguluyor, yani görsel kanalında şiddet konusu
panelde açık görünüyor ama hiçbir görseli engellemiyordu. Eşleme artık kanal başına ayrı
(model_service/adapters/litellm_moderation.py) ve görselde şiddeti violence kategorileri veriyor.
O kategorilerin eşiği metninkinden farklı olmak zorunda: metin ölçümünde aynı kategoriler eşiği
0,48'den 0,61'e çıkarmıştı. Görselde hiç ölçüm olmadığı için daha temkinli bir değer yazıyorum.

Revision ID: a7c5f2e81d43
Revises: d4e8c1b9f237
Create Date: 2026-12-28 11:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7c5f2e81d43"
down_revision: str | Sequence[str] | None = "d4e8c1b9f237"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Kodun kendi kopyası (domain/moderation_topic.py). Eski bir migration sonradan değişen kodu
# okumamalı; tests/ altındaki bir test ikisini karşılaştırır.
IMAGE_THRESHOLD = 0.70
TEXT_THRESHOLD = 0.48

UPDATE = sa.text(
    """
    UPDATE tbl_moderation_thresholds
       SET threshold = :threshold
     WHERE channel = 'image_input' AND topic = 'violence'
    """
)


def upgrade() -> None:
    op.execute(UPDATE.bindparams(threshold=IMAGE_THRESHOLD))


def downgrade() -> None:
    op.execute(UPDATE.bindparams(threshold=TEXT_THRESHOLD))
