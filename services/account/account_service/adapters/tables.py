"""account veritabanının tabloları (SQLAlchemy).

Tablolar services/account/SCHEMA.md dosyasına göre buraya eklenir.
Alembic yeni bir migration yazarken bu tanımlarla veritabanını karşılaştırır.
"""

from datetime import datetime

from codit_platform.db import NAMING_CONVENTION
from codit_platform.outbox import outbox_table
from sqlalchemy import (
    UUID,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Table,
    Text,
    func,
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
)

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

# Giden olaylar (user.registered, user.deleted). Tanımı libs/platform'da,
# bütün servislerde aynı. Olayı iş verisiyle aynı transaction'da write_event yazar.
outbox = outbox_table(metadata)
