"""account veritabanının tabloları (SQLAlchemy).

Tablolar services/account/SCHEMA.md dosyasına göre buraya eklenir.
Alembic yeni bir migration yazarken bu tanımlarla veritabanını karşılaştırır.
"""

from datetime import datetime

from codit_platform.audit import audit_logs_table
from codit_platform.db import NAMING_CONVENTION
from codit_platform.outbox import outbox_table
from sqlalchemy import (
    ARRAY,
    UUID,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    false,
    func,
    text,
)

metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _timestamp(name: str) -> Column[datetime]:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


# Kullanıcı profilleri. E-posta burada durmaz, Keycloak'tadır.
users = Table(
    "tbl_users",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("keycloak_sub", Text, nullable=False, unique=True),
    Column("display_name", Text, nullable=False),
    _timestamp("created_at"),
    _timestamp("updated_at"),
    # Boşsa hesap açıktır.
    Column("deleted_at", DateTime(timezone=True)),
    # Silinen hesabın Keycloak'taki girişi kapatılınca dolar. O zamana kadar worker dener.
    Column("identity_closed_at", DateTime(timezone=True)),
    # Keycloak'taki kayıt silinip buradaki ad ve kimlik değiştirilince dolar.
    Column("identity_erased_at", DateTime(timezone=True)),
    # Doluysa yönetici üyeyi engellemiştir.
    Column("blocked_at", DateTime(timezone=True)),
    # Engel ya da kaldırılması Keycloak'a henüz işlenmedi. O zamana kadar worker dener.
    Column("is_block_pending", Boolean, nullable=False, server_default=false()),
)
# Paneldeki liste, en yeni üye üstte.
Index("ix_tbl_users_created_at_id", users.c.created_at, users.c.id)

workspaces = Table(
    "tbl_workspaces",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("name", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("created_by", UUID(as_uuid=True), ForeignKey("tbl_users.id"), nullable=False),
    _timestamp("created_at"),
    _timestamp("updated_at"),
    CheckConstraint("kind IN ('personal', 'team')", name="kind"),
)
# Bir kullanıcının en fazla bir kişisel alanı olur, ekip alanlarında sınır yoktur.
Index(
    "uq_tbl_workspaces_personal",
    workspaces.c.created_by,
    unique=True,
    postgresql_where=workspaces.c.kind == "personal",
)

workspace_members = Table(
    "tbl_workspace_members",
    metadata,
    Column("workspace_id", UUID(as_uuid=True), ForeignKey("tbl_workspaces.id"), primary_key=True),
    # Birincil anahtar workspace_id ile başlar. "Bu kullanıcı hangi alanlarda üye?" sorusu
    # için user_id'nin ayrı bir index'i gerekir.
    Column("user_id", UUID(as_uuid=True), ForeignKey("tbl_users.id"), primary_key=True, index=True),
    Column("role", Text, nullable=False),
    _timestamp("created_at"),
    CheckConstraint("role IN ('owner', 'member')", name="role"),
)

# Onay geçmişi. Her karar yeni bir satırdır, satırlar değiştirilmez.
consents = Table(
    "tbl_consents",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("user_id", UUID(as_uuid=True), ForeignKey("tbl_users.id"), nullable=False),
    Column("consent_type", Text, nullable=False),
    Column("document_version", Text, nullable=False),
    Column("granted", Boolean, nullable=False),
    _timestamp("created_at"),
    CheckConstraint(
        "consent_type IN ('terms', 'privacy_notice', 'product_improvement', "
        "'cross_border_transfer', 'marketing')",
        name="consent_type",
    ),
)
# "Bu kullanıcının her türdeki son kararı ne?"
Index(
    "ix_tbl_consents_latest",
    consents.c.user_id,
    consents.c.consent_type,
    consents.c.created_at.desc(),
)

# Üye olmayan ziyaretçilerin deneme oturumları. IP ve cihaz kimliği açık halde yazılmaz.
trial_sessions = Table(
    "tbl_trial_sessions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("ip_hash", Text, nullable=False),
    Column("device_hash", Text, nullable=False),
    # Ziyaretçi üye olunca ya da giriş yapınca dolar.
    Column("user_id", UUID(as_uuid=True), ForeignKey("tbl_users.id"), index=True),
    _timestamp("created_at"),
    Column("claimed_at", DateTime(timezone=True)),
    CheckConstraint("(user_id IS NULL) = (claimed_at IS NULL)", name="claim"),
)
Index("ix_tbl_trial_sessions_created_at", trial_sessions.c.created_at)

# Kullanılan ücretsiz mesajlar. Günlük hak, IP sınırı ve günlük tavan bu satırlardan sayılır.
trial_messages = Table(
    "tbl_trial_messages",
    metadata,
    Column("message_id", UUID(as_uuid=True), primary_key=True),
    Column(
        "trial_session_id",
        UUID(as_uuid=True),
        ForeignKey("tbl_trial_sessions.id"),
        nullable=False,
        index=True,
    ),
    # Hata veren cevabın yeniden denenmesi. Dolu satır haktan sayılmaz.
    Column("retry_of", UUID(as_uuid=True), ForeignKey("tbl_trial_messages.message_id"), index=True),
    _timestamp("created_at"),
)
Index("ix_tbl_trial_messages_created_at", trial_messages.c.created_at)

# Misafirin yazma ayarı ve günlük sınırları. Tek satırlıktır, başlangıç değerini migration yazar.
trial_settings = Table(
    "tbl_trial_settings",
    metadata,
    # Yalnızca true olabilir, bu yüzden ikinci bir satır yazılamaz.
    Column("id", Boolean, primary_key=True, server_default=text("true")),
    Column("is_open", Boolean, nullable=False),
    Column("messages_per_device", Integer, nullable=False),
    Column("messages_per_ip", Integer, nullable=False),
    Column("daily_cap", Integer, nullable=False),
    CheckConstraint("id", name="single_row"),
    CheckConstraint("messages_per_device BETWEEN 1 AND 20", name="messages_per_device"),
    CheckConstraint("messages_per_ip BETWEEN 1 AND 500", name="messages_per_ip"),
    CheckConstraint("daily_cap BETWEEN 1 AND 5000", name="daily_cap"),
)

# Üyelik kime açık. Tek satırlıktır, başlangıç değerini migration yazar.
signup_settings = Table(
    "tbl_signup_settings",
    metadata,
    Column("id", Boolean, primary_key=True, server_default=text("true")),
    Column("open_to", Text, nullable=False),
    Column("domains", ARRAY(Text), nullable=False),
    CheckConstraint("id", name="single_row"),
    CheckConstraint("open_to IN ('everyone', 'domains')", name="open_to"),
    # Boş liste "kimse" ya da "herkes" diye okunabilirdi, bu yüzden kısıtlıyken boş olamaz.
    CheckConstraint(
        "cardinality(domains) <= 20 AND (open_to = 'everyone' OR cardinality(domains) >= 1)",
        name="domains",
    ),
)

# Üyeliğe kabul edilmeyen kişiler. Adları ve e-postaları yalnızca Keycloak'ta durur, worker bu
# listeye bakıp oradaki kaydı siler.
rejected_signups = Table(
    "tbl_rejected_signups",
    metadata,
    Column("keycloak_sub", Text, primary_key=True),
    _timestamp("rejected_at"),
)

# Giden olaylar (user.registered, user.deleted). Tanımı libs/platform'da,
# bütün servislerde aynı. Olayı iş verisiyle aynı transaction'da write_event yazar.
outbox = outbox_table(metadata)

# Yöneticilerin üyeler ve ayarlar üzerindeki işlemleri (ADR 0008).
audit_logs = audit_logs_table(metadata)
