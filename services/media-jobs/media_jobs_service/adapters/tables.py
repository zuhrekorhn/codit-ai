"""media-jobs veritabanının tabloları (SQLAlchemy).

Tablolar services/media-jobs/SCHEMA.md dosyasına göre buraya eklenir.
Alembic yeni bir migration yazarken bu tanımlarla veritabanını karşılaştırır.
"""

from datetime import datetime

from codit_platform.audit import audit_logs_table
from codit_platform.consumer import processed_events_table
from codit_platform.db import NAMING_CONVENTION
from codit_platform.deleted_accounts import deleted_accounts_table
from codit_platform.outbox import outbox_table
from sqlalchemy import (
    ARRAY,
    UUID,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from media_jobs_service.domain.image_file import MAX_FILE_BYTES

metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _timestamp(name: str) -> Column[datetime]:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


def _non_negative(*columns: str) -> str:
    return " AND ".join(f"({column} IS NULL OR {column} >= 0)" for column in columns)


# Her görsel isteği için bir satır. Durumu değişir, durum yalnızca ileri gider.
# İstek metni hiçbir sütunda yoktur, yalnızca bayt sayısı (prompt_bytes) vardır.
media_jobs = Table(
    "tbl_media_jobs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=func.uuidv7()),
    Column("message_id", UUID(as_uuid=True), nullable=False),
    Column("conversation_id", UUID(as_uuid=True), nullable=False),
    Column("workspace_id", UUID(as_uuid=True), nullable=False),
    Column("user_id", UUID(as_uuid=True), nullable=False),
    Column("model_id", UUID(as_uuid=True), nullable=False),
    # İstekte gelen model_id. Boşsa varsayılan görsel modeli istendi. Tekrar eden istek
    # bununla karşılaştırılır.
    Column("requested_model_id", UUID(as_uuid=True)),
    Column("kind", Text, nullable=False),
    Column("gateway_model_name", Text, nullable=False),
    # Sağlayıcı anahtarının model'deki kimliği. Eski işlerde ve kaydı olmayan anahtarda boş.
    Column("key_id", UUID(as_uuid=True)),
    Column("options", JSONB, nullable=False),
    Column("size", Text, nullable=False),
    Column("width", Integer, nullable=False),
    Column("height", Integer, nullable=False),
    Column("prompt_bytes", Integer, nullable=False),
    Column("status", Text, nullable=False),
    Column("error_code", Text),
    Column("reservation_id", UUID(as_uuid=True)),
    Column("max_duration_seconds", Integer, nullable=False),
    Column("pricing", Text, nullable=False),
    Column("input_per_mtok", BigInteger),
    Column("output_per_mtok", BigInteger),
    Column("unit", Text),
    Column("unit_price", BigInteger),
    Column("expected_output_tokens", Integer),
    Column("typical_input_tokens", Integer),
    Column("file_id", UUID(as_uuid=True)),
    Column("estimated_cost", BigInteger, nullable=False),
    Column("typical_cost", BigInteger, nullable=False),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("cost", BigInteger),
    Column("platform_cost", BigInteger),
    Column("cost_notes", ARRAY(Text), nullable=False, server_default=text("'{}'")),
    Column("usage_estimated", Boolean, nullable=False, server_default=text("false")),
    _timestamp("created_at"),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    UniqueConstraint("message_id"),
    CheckConstraint("kind = 'image'", name="kind"),
    CheckConstraint(
        "status IN ('reserving', 'reserved', 'running', 'completed', 'failed')", name="status"
    ),
    CheckConstraint("pricing IN ('token', 'unit')", name="pricing"),
    CheckConstraint(
        "error_code IN ('provider_error', 'timeout', 'rejected', 'interrupted', 'not_started',"
        " 'save_failed')",
        name="error_code",
    ),
    CheckConstraint("(status = 'failed') = (error_code IS NOT NULL)", name="failed_has_error"),
    CheckConstraint(
        "(pricing = 'token' AND input_per_mtok IS NOT NULL AND output_per_mtok IS NOT NULL"
        " AND expected_output_tokens IS NOT NULL AND typical_input_tokens IS NOT NULL"
        " AND unit IS NULL AND unit_price IS NULL)"
        " OR (pricing = 'unit' AND unit IS NOT NULL AND unit_price IS NOT NULL"
        " AND input_per_mtok IS NULL AND output_per_mtok IS NULL"
        " AND expected_output_tokens IS NULL AND typical_input_tokens IS NULL)",
        name="pricing_fields",
    ),
    CheckConstraint("typical_cost <= estimated_cost", name="typical_le_estimated"),
    CheckConstraint("prompt_bytes BETWEEN 1 AND 16000", name="prompt_bytes"),
    CheckConstraint("max_duration_seconds BETWEEN 1 AND 3600", name="max_duration_seconds"),
    CheckConstraint("width > 0 AND height > 0", name="dimensions"),
    CheckConstraint(
        "estimated_cost >= 0 AND typical_cost >= 0 AND "
        + _non_negative(
            "cost",
            "platform_cost",
            "input_tokens",
            "output_tokens",
            "input_per_mtok",
            "output_per_mtok",
            "unit_price",
            "expected_output_tokens",
            "typical_input_tokens",
        ),
        name="non_negative",
    ),
    # Rezervi olan her iş: reserved, running, completed ve başlamış her failed. Yalnızca
    # reserving'den kapanan not_started işin rezervi boş kalabilir.
    CheckConstraint(
        "status NOT IN ('reserved', 'running', 'completed') OR reservation_id IS NOT NULL",
        name="reservation_when_held",
    ),
    CheckConstraint("started_at IS NULL OR reservation_id IS NOT NULL", name="started_reserved"),
    # Başlatma ucu işi running yaparken ikisini aynı UPDATE'te yazar.
    CheckConstraint("(started_at IS NULL) = (file_id IS NULL)", name="started_has_file"),
    CheckConstraint(
        "(status IN ('reserving', 'reserved') AND started_at IS NULL)"
        " OR (status IN ('running', 'completed') AND started_at IS NOT NULL)"
        " OR (status = 'failed' AND (error_code = 'not_started') = (started_at IS NULL))",
        name="started_when",
    ),
    CheckConstraint(
        "(status IN ('completed', 'failed')) = (finished_at IS NOT NULL)"
        " AND (finished_at IS NULL) = (cost IS NULL)"
        " AND (finished_at IS NULL) = (platform_cost IS NULL)",
        name="finished_has_cost",
    ),
    CheckConstraint(
        "error_code IS DISTINCT FROM 'not_started' OR (cost = 0 AND platform_cost = 0)",
        name="not_started_free",
    ),
    Index(
        "ix_tbl_media_jobs_created_at_waiting",
        "created_at",
        postgresql_where=text("status IN ('reserving', 'reserved')"),
    ),
    Index(
        "ix_tbl_media_jobs_started_at_running",
        "started_at",
        postgresql_where=text("status = 'running'"),
    ),
    # Son bir saatte kapanan işler (adapters/job_gauges.py).
    Index(None, "finished_at"),
    Index(None, "workspace_id"),
)

# Dosyalar. Dosyanın kendisi depoda, kendi anahtarıyla şifreli durur. Anahtar bu satırdadır,
# dosya silinince aynı transaction'da boşaltılır (ADR 0016).
media_files = Table(
    "tbl_media_files",
    metadata,
    # Üretilen görselde işin file_id'sidir, başlatma ucu yazar.
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("job_id", UUID(as_uuid=True), ForeignKey("tbl_media_jobs.id", ondelete="RESTRICT")),
    Column("workspace_id", UUID(as_uuid=True), nullable=False),
    Column("conversation_id", UUID(as_uuid=True)),
    Column("origin", Text, nullable=False),
    Column("object_key", Text, nullable=False),
    Column("content_type", Text, nullable=False),
    Column("size_bytes", BigInteger, nullable=False),
    Column("width", Integer, nullable=False),
    Column("height", Integer, nullable=False),
    Column("key_encrypted", LargeBinary),
    Column("master_key_id", Text),
    _timestamp("created_at"),
    Column("deleted_at", DateTime(timezone=True)),
    UniqueConstraint("object_key"),
    CheckConstraint("origin IN ('generated', 'uploaded')", name="origin"),
    CheckConstraint(
        "(origin = 'generated' AND job_id IS NOT NULL AND conversation_id IS NOT NULL)"
        " OR (origin = 'uploaded' AND job_id IS NULL)",
        name="origin_links",
    ),
    CheckConstraint("object_key = workspace_id::text || '/' || id::text", name="object_key"),
    # SVG ve HTML hiçbir zaman kabul edilmez.
    CheckConstraint(
        "content_type IN ('image/png', 'image/jpeg', 'image/webp')", name="content_type"
    ),
    CheckConstraint(f"size_bytes BETWEEN 1 AND {MAX_FILE_BYTES}", name="size_bytes"),
    CheckConstraint("width > 0 AND height > 0", name="dimensions"),
    CheckConstraint(
        "(deleted_at IS NULL) = (key_encrypted IS NOT NULL)"
        " AND (key_encrypted IS NULL) = (master_key_id IS NULL)",
        name="key_state",
    ),
    Index(None, "job_id"),
    Index(None, "workspace_id"),
    Index(None, "conversation_id"),
    # Silinmek üzere işaretlenen dosyalar (adapters/sql_file_deletions.py).
    Index(
        "ix_tbl_media_files_deleted_at_marked",
        "deleted_at",
        postgresql_where=text("deleted_at IS NOT NULL"),
    ),
)

# chat iş açılmadan önce iptal isterse bırakılan iz. 1 gün sonra silinir.
job_cancellations = Table(
    "tbl_job_cancellations",
    metadata,
    Column("message_id", UUID(as_uuid=True), primary_key=True),
    _timestamp("created_at"),
    Index(None, "created_at"),
)

# Saatlik yükleme sınırı. Tek satırlıktır, başlangıç değerini migration yazar.
upload_settings = Table(
    "tbl_upload_settings",
    metadata,
    # Yalnızca true olabilir, bu yüzden ikinci bir satır yazılamaz.
    Column("id", Boolean, primary_key=True, server_default=text("true")),
    Column("images_per_hour", Integer, nullable=False),
    CheckConstraint("id", name="single_row"),
    CheckConstraint("images_per_hour BETWEEN 5 AND 300", name="images_per_hour"),
)

# Yönetici işlemlerinin kaydı (ADR 0008). Tanımı libs/platform'da.
audit_logs = audit_logs_table(metadata)

outbox = outbox_table(metadata)

processed_events = processed_events_table(metadata)
deleted_accounts = deleted_accounts_table(metadata)

# chat'in kalıcı sildiği sohbetler (conversation.purged). Silmeden sonra biten işin dosyası ve
# dosyasız iş kaydı bu listeden bulunur. 90 gün sonra silinir (adapters/cleanup.py).
deleted_conversations = Table(
    "tbl_deleted_conversations",
    metadata,
    Column("conversation_id", UUID(as_uuid=True), primary_key=True),
    Column("workspace_id", UUID(as_uuid=True), nullable=False),
    _timestamp("deleted_at"),
    Index(None, "deleted_at"),
)
