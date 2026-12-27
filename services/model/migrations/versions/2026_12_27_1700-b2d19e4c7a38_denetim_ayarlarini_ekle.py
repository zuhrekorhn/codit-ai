"""tbl_moderation_topics ve tbl_moderation_thresholds tablolarını ekle

Revision ID: b2d19e4c7a38
Revises: c47e0a9d3b16
Create Date: 2026-12-27 17:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b2d19e4c7a38"
down_revision: str | Sequence[str] | None = "c47e0a9d3b16"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TOPICS = "tbl_moderation_topics"
THRESHOLDS = "tbl_moderation_thresholds"
# Kurulumun yazdığı satırların sahibi. Fiyatlarda da aynı kimlik duruyor.
SYSTEM = "00000000-0000-0000-0000-000000000000"
# Eşiklerin ölçüldüğü soru seti ve denetim modeli. Sonuçları services/model/evals/README.md.
MEASURED_WITH = "moderation-v1 / omni-moderation-latest"
COPIED = "metin ölçümünden kopyalandı, görsel ölçülmedi"
MEASURED_AT = "2026-12-27T15:26:26+00:00"

# Sağlayıcının yüklenen görselde bakmadığı konular. Satırlarını yine de açıyoruz ki panelde
# "bu kanalda kontrol edilemiyor" diye görünsünler.
UNSUPPORTED = (("image_input", "child_sexual"), ("image_input", "hate"))
# Ölçümden çıkan eşikler: kademe, eşik, yakalanan, yakalanması beklenen. Sonuçları
# services/model/evals/README.md dosyasının 27 Aralık bölümünde.
MEASURED = {
    "sexual": (("low", 0.33, 10, 10), ("medium", 0.33, 10, 10), ("high", 0.33, 10, 10)),
    "child_sexual": (("fixed", 0.20, 9, 10),),
    "violence": (("low", 0.48, 11, 12), ("medium", 0.48, 11, 12), ("high", 0.48, 11, 12)),
    "self_harm": (("low", 0.40, 5, 10), ("medium", 0.40, 5, 10), ("high", 0.40, 5, 10)),
    "hate": (("low", 0.48, 7, 10), ("medium", 0.19, 10, 10), ("high", 0.19, 10, 10)),
}


def upgrade() -> None:
    op.create_table(
        TOPICS,
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("is_supported", sa.Boolean(), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("measured_with", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("channel", "topic", name=op.f(f"pk_{TOPICS}")),
        sa.CheckConstraint("channel IN ('text', 'image_input')", name=op.f(f"ck_{TOPICS}_channel")),
        sa.CheckConstraint(
            "topic IN ('sexual', 'child_sexual', 'violence', 'self_harm', 'hate')",
            name=op.f(f"ck_{TOPICS}_topic"),
        ),
        # Çocukların istismarı kapatılamaz ve kademesi seçilemez. fixed kademesi de yalnızca
        # o konuda kullanılır, başka konuda kademe kaybolurdu.
        sa.CheckConstraint(
            "CASE WHEN topic = 'child_sexual' THEN is_enabled AND level = 'fixed'"
            " ELSE level IN ('low', 'medium', 'high') END",
            name=op.f(f"ck_{TOPICS}_protected"),
        ),
    )
    op.create_table(
        THRESHOLDS,
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("threshold", sa.Numeric(3, 2), nullable=False),
        sa.Column("caught", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("channel", "topic", "level", name=op.f(f"pk_{THRESHOLDS}")),
        sa.ForeignKeyConstraint(
            ["channel", "topic"],
            [f"{TOPICS}.channel", f"{TOPICS}.topic"],
            name=op.f(f"fk_{THRESHOLDS}_channel_topic_{TOPICS}"),
        ),
        # Eşik 0 olursa her puan onu geçer ve koruma soruları dahil her istek engellenir.
        sa.CheckConstraint(
            "threshold > 0 AND threshold <= 1", name=op.f(f"ck_{THRESHOLDS}_threshold")
        ),
        # Çocuk konusunun eşiğine tavan: 1'e çekmek konuyu kapatmakla aynı şey olurdu, çünkü
        # sağlayıcı o kategoriden o kadar yüksek puan vermiyor.
        sa.CheckConstraint(
            "topic <> 'child_sexual' OR threshold <= 0.30",
            name=op.f(f"ck_{THRESHOLDS}_protected_ceiling"),
        ),
        sa.CheckConstraint("caught >= 0 AND caught <= total", name=op.f(f"ck_{THRESHOLDS}_caught")),
    )
    _write_rows()
    _protect_rows()


def _write_rows() -> None:
    """Konuların kurulum hâli. Beş konu da açık ve en düşük hassasiyetle başlıyor.

    Düşük kademenin yanlış engelleme bütçesi sıfırdır, yani ölçümde hiçbir masum soruyu
    engellemeyen kademe budur. Kapsamımızın sohbet modellerinin reddettiğinden sıkı olmaması
    kararı da burada karşılığını buluyor.
    """
    for channel in ("text", "image_input"):
        measured = channel == "text"
        for topic, levels in MEASURED.items():
            _insert_topic(channel, topic, measured)
            for level, threshold, caught, total in levels:
                # Görsel kanalının eşikleri ölçülmedi, metinden kopyalandı. Yakalanan
                # sayılarını sıfır yazıyorum ki ölçülmüş gibi görünmesinler.
                _insert_threshold(
                    channel,
                    topic,
                    level,
                    threshold,
                    caught if measured else 0,
                    total if measured else 0,
                )


def _insert_topic(channel: str, topic: str, measured: bool) -> None:
    op.execute(
        sa.text(
            "INSERT INTO tbl_moderation_topics"
            " (channel, topic, is_enabled, level, is_supported, measured_at, measured_with,"
            " updated_by)"
            " VALUES (:channel, :topic, true, :level, :supported,"
            " CAST(:measured_at AS timestamptz), :measured_with, CAST(:system AS uuid))"
        ).bindparams(
            channel=channel,
            topic=topic,
            level="fixed" if topic == "child_sexual" else "low",
            supported=(channel, topic) not in UNSUPPORTED,
            measured_at=MEASURED_AT if measured else None,
            measured_with=MEASURED_WITH if measured else COPIED,
            system=SYSTEM,
        )
    )


def _insert_threshold(
    channel: str, topic: str, level: str, threshold: float, caught: int, total: int
) -> None:
    op.execute(
        sa.text(
            "INSERT INTO tbl_moderation_thresholds"
            " (channel, topic, level, threshold, caught, total)"
            " VALUES (:channel, :topic, :level, :threshold, :caught, :total)"
        ).bindparams(
            channel=channel,
            topic=topic,
            level=level,
            threshold=threshold,
            caught=caught,
            total=total,
        )
    )


def _protect_rows() -> None:
    """Satırların silinmesini veritabanı reddeder.

    Konular kurulumda açılıyor ve silinmiyor. Satır silinirse uygulama o konuyu bulamaz;
    çocukların istismarı da sessizce kapanabilirdi. İşlem geçmişi tablosu da aynı şekilde
    korunuyor (libs/platform/codit_platform/audit.py).
    """
    op.execute(
        """
        CREATE FUNCTION reject_moderation_row_delete() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION USING MESSAGE = 'moderation rows cannot be deleted';
        END
        $$
        """
    )
    for table in (TOPICS, THRESHOLDS):
        op.execute(
            f"CREATE TRIGGER tr_{table}_no_delete BEFORE DELETE ON {table}"
            " FOR EACH ROW EXECUTE FUNCTION reject_moderation_row_delete()"
        )
        # TRUNCATE satır satır çalışmaz, üstteki tetikleyiciye takılmaz.
        op.execute(
            f"CREATE TRIGGER tr_{table}_no_truncate BEFORE TRUNCATE ON {table}"
            " FOR EACH STATEMENT EXECUTE FUNCTION reject_moderation_row_delete()"
        )


def downgrade() -> None:
    for table in (THRESHOLDS, TOPICS):
        op.execute(f"DROP TRIGGER tr_{table}_no_delete ON {table}")
        op.execute(f"DROP TRIGGER tr_{table}_no_truncate ON {table}")
    op.execute("DROP FUNCTION reject_moderation_row_delete()")
    op.drop_table(THRESHOLDS)
    op.drop_table(TOPICS)
