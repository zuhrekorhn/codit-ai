"""billing veritabanının tabloları (SQLAlchemy).

Tablolar services/billing/SCHEMA.md dosyasına göre buraya eklenir.
Alembic yeni bir migration yazarken bu tanımlarla veritabanını karşılaştırır.
"""

from datetime import datetime

from codit_platform.audit import audit_logs_table
from codit_platform.consumer import processed_events_table
from codit_platform.db import NAMING_CONVENTION
from codit_platform.deleted_accounts import deleted_accounts_table
from sqlalchemy import (
    ARRAY,
    UUID,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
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

metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _timestamp(name: str) -> Column[datetime]:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


# Giren krediler. Satır değiştirilmez ve silinmez, kalan kredi hareketlerden hesaplanır.
# id UUIDv7'dir. Zamana göre sıralanır, aynı anda yazılan satırların sırasını korur.
credit_grants = Table(
    "tbl_credit_grants",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=func.uuidv7()),
    Column("workspace_id", UUID(as_uuid=True), nullable=False),
    Column("source", Text, nullable=False),
    Column("source_ref", UUID(as_uuid=True)),
    Column("amount_millicredits", BigInteger, nullable=False),
    Column("note", Text),
    _timestamp("granted_at"),
    Column("expires_at", DateTime(timezone=True)),
    UniqueConstraint("source", "source_ref"),
    # Hareketin, tahsisiyle aynı çalışma alanında olmasını FK bununla sağlar.
    UniqueConstraint("id", "workspace_id"),
    CheckConstraint("amount_millicredits > 0", name="amount_millicredits"),
    CheckConstraint("source IN ('subscription', 'pack', 'trial', 'adjustment')", name="source"),
    CheckConstraint("source = 'adjustment' OR source_ref IS NOT NULL", name="source_ref"),
    CheckConstraint("expires_at > granted_at", name="expires_at"),
    Index(None, "workspace_id", "expires_at"),
)

# Cevap bitene kadar kenara ayrılan kredi. Defter satırı değildir, durumu değişir.
credit_reservations = Table(
    "tbl_credit_reservations",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=func.uuidv7()),
    Column("workspace_id", UUID(as_uuid=True), nullable=False),
    Column("source", Text, nullable=False),
    # Hesap silindikten 7 gün sonra boşaltılır.
    Column("ref_id", UUID(as_uuid=True)),
    Column("is_free", Boolean, nullable=False),
    Column("estimated_millicredits", BigInteger, nullable=False),
    Column("actual_millicredits", BigInteger),
    Column("uncovered_millicredits", BigInteger),
    Column("status", Text, nullable=False),
    _timestamp("created_at"),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("closed_at", DateTime(timezone=True)),
    UniqueConstraint("source", "ref_id"),
    UniqueConstraint("id", "workspace_id"),
    CheckConstraint("source IN ('chat', 'media')", name="source"),
    CheckConstraint("status IN ('open', 'settled', 'cancelled', 'expired')", name="status"),
    CheckConstraint(
        "estimated_millicredits >= 0 AND actual_millicredits >= 0 AND uncovered_millicredits >= 0",
        name="not_negative",
    ),
    CheckConstraint(
        "num_nonnulls(actual_millicredits, uncovered_millicredits)"
        " = CASE WHEN status = 'settled' THEN 2 ELSE 0 END",
        name="settled",
    ),
    CheckConstraint("(status = 'open') = (closed_at IS NULL)", name="closed_at"),
    CheckConstraint("status <> 'open' OR ref_id IS NOT NULL", name="ref_id"),
    CheckConstraint("expires_at > created_at", name="expires_at"),
    Index(
        "ix_tbl_credit_reservations_workspace_id_open",
        "workspace_id",
        postgresql_where=text("status = 'open'"),
    ),
    Index(
        "ix_tbl_credit_reservations_expires_at_open",
        "expires_at",
        postgresql_where=text("status = 'open'"),
    ),
)

# Düşen krediler. Her satır hangi tahsisten düştüğünü gösterir. Satır değiştirilmez ve silinmez.
credit_transactions = Table(
    "tbl_credit_transactions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=func.uuidv7()),
    Column("workspace_id", UUID(as_uuid=True), nullable=False),
    Column("grant_id", UUID(as_uuid=True), nullable=False),
    Column("type", Text, nullable=False),
    Column("amount_millicredits", BigInteger, nullable=False),
    Column("reservation_id", UUID(as_uuid=True)),
    Column("note", Text),
    _timestamp("created_at"),
    # Kurala göre verilecek adlar PostgreSQL'in 63 karakterlik sınırını aşıyor.
    ForeignKeyConstraint(
        ["grant_id", "workspace_id"],
        ["tbl_credit_grants.id", "tbl_credit_grants.workspace_id"],
        name="fk_tbl_credit_transactions_grant",
    ),
    ForeignKeyConstraint(
        ["reservation_id", "workspace_id"],
        ["tbl_credit_reservations.id", "tbl_credit_reservations.workspace_id"],
        name="fk_tbl_credit_transactions_reservation",
    ),
    CheckConstraint("amount_millicredits < 0", name="amount_millicredits"),
    CheckConstraint("type IN ('spend', 'expire', 'revoke')", name="type"),
    CheckConstraint("(type = 'spend') = (reservation_id IS NOT NULL)", name="reservation_id"),
    # Tahsisin kalanı yalnızca index okunarak toplanabilsin diye tutar da index'te.
    Index(None, "grant_id", postgresql_include=["amount_millicredits"]),
    Index(None, "workspace_id", "created_at", "id"),
    Index(
        "uq_tbl_credit_transactions_grant_id_expire",
        "grant_id",
        unique=True,
        postgresql_where=text("type = 'expire'"),
    ),
    # Bir cevap aynı tahsisten yalnızca bir kez düşebilir.
    Index(
        "uq_tbl_credit_transactions_reservation_id_grant_id_spend",
        "reservation_id",
        "grant_id",
        unique=True,
        postgresql_where=text("type = 'spend'"),
    ),
)

# Günlük frene giren işler. Misafirin kredi rezervi yoktur, onun tek kaydı budur.
# İstek tekrar gelince de buradan tanınır.
spendings = Table(
    "tbl_spendings",
    metadata,
    Column("source", Text, primary_key=True),
    Column("ref_id", UUID(as_uuid=True), primary_key=True),
    Column("workspace_id", UUID(as_uuid=True)),
    Column("trial_session_id", UUID(as_uuid=True)),
    Column("kind", Text),
    # İptal rezervden önce gelirse boş kalır.
    Column("max_duration_seconds", Integer),
    Column("day", Date, nullable=False),
    Column("is_free", Boolean, nullable=False),
    Column("estimated_cost", BigInteger, nullable=False),
    Column("reported_cost", BigInteger),
    Column("counted_cost", BigInteger, nullable=False),
    Column("status", Text, nullable=False),
    _timestamp("created_at"),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    # Cevabın bittiği an. Günlük toplamlar usage ile bu ana göre karşılaştırılır.
    Column("occurred_at", DateTime(timezone=True)),
    CheckConstraint("source IN ('chat', 'media', 'model')", name="source"),
    CheckConstraint("status IN ('open', 'reported', 'cancelled')", name="status"),
    # model'in kendi isteğinde kimin mesajı olduğu bilinmez, yer de ayrılmaz.
    CheckConstraint(
        "source <> 'model' OR (status = 'reported' AND NOT is_free"
        " AND num_nonnulls(workspace_id, trial_session_id) = 0)",
        name="model",
    ),
    CheckConstraint(
        "num_nonnulls(workspace_id, trial_session_id) = 1 OR source = 'model'"
        " OR (status = 'cancelled' AND num_nonnulls(workspace_id, trial_session_id) = 0)",
        name="owner",
    ),
    # IN boş değerde NULL döner, NULL da kuraldan geçer. Boşluğa bu yüzden ayrıca bakılır.
    CheckConstraint("kind IN ('image', 'video')", name="kind"),
    CheckConstraint(
        "CASE source WHEN 'media' THEN kind IS NOT NULL OR status = 'cancelled'"
        " ELSE kind IS NULL END",
        name="kind_source",
    ),
    CheckConstraint(
        "estimated_cost >= 0 AND reported_cost >= 0 AND counted_cost >= 0", name="not_negative"
    ),
    CheckConstraint("(status = 'reported') = (reported_cost IS NOT NULL)", name="reported_cost"),
    Index("ix_tbl_spendings_workspace_id_day", "workspace_id", "day"),
    Index(None, "created_at"),
    Index(
        "ix_tbl_spendings_workspace_id_open",
        "workspace_id",
        postgresql_where=text("status = 'open'"),
    ),
)

# Günün sayaçları. tbl_spendings'in toplamıdır, her istekte bütün gün toplanmasın diye tutulur.
daily_spending = Table(
    "tbl_daily_spending",
    metadata,
    # İstanbul saatiyle gün.
    Column("day", Date, primary_key=True),
    Column("total_spent_cost", BigInteger, nullable=False, server_default=text("0")),
    Column("total_reserved_cost", BigInteger, nullable=False, server_default=text("0")),
    Column("free_spent_cost", BigInteger, nullable=False, server_default=text("0")),
    Column("free_reserved_cost", BigInteger, nullable=False, server_default=text("0")),
    Column("free_guest_spent_cost", BigInteger, nullable=False, server_default=text("0")),
    CheckConstraint(
        "total_spent_cost >= 0 AND total_reserved_cost >= 0 AND free_spent_cost >= 0"
        " AND free_reserved_cost >= 0 AND free_guest_spent_cost >= 0",
        name="not_negative",
    ),
)

# Günlük sınırlar. Tek satırlıktır, panelden değişir. Başlangıç değerlerini migration yazar.
spending_limits = Table(
    "tbl_spending_limits",
    metadata,
    # Yalnızca true olabilir, bu yüzden ikinci bir satır yazılamaz.
    Column("id", Boolean, primary_key=True, server_default=text("true")),
    Column("total_limit_cost", BigInteger, nullable=False),
    Column("free_limit_cost", BigInteger, nullable=False),
    Column("free_workspace_limit_cost", BigInteger, nullable=False),
    # Bir çalışma alanında aynı anda süren cevap ve görsel.
    Column("max_open_answers", Integer, nullable=False, server_default=text("3")),
    # Bir çalışma alanının genel sınırdan bir günde kullanabileceği yüzde. 100 ise sınır yoktur.
    Column("workspace_share_percent", Integer, nullable=False, server_default=text("100")),
    _timestamp("updated_at"),
    CheckConstraint("id", name="single_row"),
    CheckConstraint(
        "0 <= free_workspace_limit_cost AND free_workspace_limit_cost <= free_limit_cost"
        " AND free_limit_cost <= total_limit_cost",
        name="order",
    ),
    CheckConstraint("max_open_answers BETWEEN 1 AND 20", name="max_open_answers"),
    CheckConstraint("workspace_share_percent BETWEEN 10 AND 100", name="workspace_share_percent"),
)

# 1 doların ekranda kaç kredi olarak göründüğü. Tek satırlıktır, başlangıç değerini migration yazar.
credit_rate = Table(
    "tbl_credit_rate",
    metadata,
    Column("id", Boolean, primary_key=True, server_default=text("true")),
    Column("credits_per_usd", Integer, nullable=False),
    CheckConstraint("id", name="single_row"),
    # Oran milikrediye tam bölünmezse 1 kredi tam sayı olmaz.
    CheckConstraint(
        "credits_per_usd > 0 AND 1000000 % credits_per_usd = 0", name="credits_per_usd"
    ),
)

# Satılacak aylık planlar. Satır silinmez, is_active kapatılır.
plans = Table(
    "tbl_plans",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=func.uuidv7()),
    Column("name", Text, nullable=False, unique=True),
    Column("price_usd_cents", BigInteger, nullable=False),
    Column("millicredits", BigInteger, nullable=False),
    Column("features", ARRAY(Text), nullable=False),
    Column("is_active", Boolean, nullable=False),
    _timestamp("created_at"),
    _timestamp("updated_at"),
    CheckConstraint("price_usd_cents > 0 AND millicredits > 0", name="positive"),
    CheckConstraint("features <@ ARRAY['image', 'video']", name="features"),
)

# Satılacak ek kredi paketleri. Kuralları planlarla aynıdır.
credit_packs = Table(
    "tbl_credit_packs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=func.uuidv7()),
    Column("name", Text, nullable=False, unique=True),
    Column("price_usd_cents", BigInteger, nullable=False),
    Column("millicredits", BigInteger, nullable=False),
    Column("is_active", Boolean, nullable=False),
    _timestamp("created_at"),
    _timestamp("updated_at"),
    CheckConstraint("price_usd_cents > 0 AND millicredits > 0", name="positive"),
)

# Hoş geldin kredisinin ayarı. Tek satırlıktır, başlangıç değerini migration yazar.
welcome_settings = Table(
    "tbl_welcome_settings",
    metadata,
    Column("id", Boolean, primary_key=True, server_default=text("true")),
    Column("is_enabled", Boolean, nullable=False),
    Column("amount_millicredits", BigInteger, nullable=False),
    CheckConstraint("id", name="single_row"),
    CheckConstraint("amount_millicredits > 0", name="amount_positive"),
)

# Hoş geldin kredisi kapalıyken gelen alanlar. Kredi sonradan açılınca onlara yazılmaz.
welcome_skips = Table(
    "tbl_welcome_skips",
    metadata,
    Column("workspace_id", UUID(as_uuid=True), primary_key=True),
    _timestamp("created_at"),
)

# Elle kredi verirken gönderilen Idempotency-Key'ler. Aynı istek tekrar gelirse yeni kredi
# verilmez, grant_id'deki giriş döner. scope_id krediyi veren yöneticidir.
idempotency_keys = Table(
    "tbl_idempotency_keys",
    metadata,
    Column("scope_id", UUID(as_uuid=True), primary_key=True),
    Column("key", UUID(as_uuid=True), primary_key=True),
    # Hash'e giren not zaten tbl_credit_grants'ta düz durur, bu yüzden hash şifrelenmez.
    Column("request_hash", LargeBinary, nullable=False),
    Column("grant_id", UUID(as_uuid=True), ForeignKey("tbl_credit_grants.id"), nullable=False),
    _timestamp("created_at"),
)

# İşlenmiş olayların kimlikleri. Tanımı libs/platform'da.
processed_events = processed_events_table(metadata)

# Silinmiş hesapların çalışma alanları. Tanımı libs/platform'da.
deleted_accounts = deleted_accounts_table(metadata)

# Admin işlemlerinin kaydı. Tanımı libs/platform'da.
audit_logs = audit_logs_table(metadata)
