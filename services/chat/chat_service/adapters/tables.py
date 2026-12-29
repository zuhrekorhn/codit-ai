"""chat veritabanının tabloları (SQLAlchemy).

Tablolar services/chat/SCHEMA.md dosyasına göre buraya eklenir.
Alembic yeni bir migration yazarken bu tanımlarla veritabanını karşılaştırır.
"""

from datetime import datetime

from codit_platform.audit import audit_logs_table
from codit_platform.consumer import processed_events_table
from codit_platform.db import NAMING_CONVENTION
from codit_platform.deleted_accounts import deleted_accounts_table
from codit_platform.outbox import outbox_table
from sqlalchemy import (
    UUID,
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
    false,
    func,
    text,
    true,
)

metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _timestamp(name: str) -> Column[datetime]:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


# Mesajları ve başlıkları şifreleyen anahtarlar (ADR 0009). Her biri ana anahtarla kilitli
# durur, ana anahtar bu veritabanında değildir. Kullanılan bir anahtar silinemez.
data_keys = Table(
    "tbl_data_keys",
    metadata,
    Column("id", Text, primary_key=True),
    Column("wrapped_key", LargeBinary, nullable=False),
    Column("master_key_id", Text, nullable=False),
    Column("status", Text, nullable=False),
    _timestamp("created_at"),
    Column("retired_at", DateTime(timezone=True)),
    CheckConstraint("status IN ('active', 'retired')", name="status"),
    CheckConstraint("(status = 'retired') = (retired_at IS NOT NULL)", name="retired_at"),
)
# Aynı anda tek etkin anahtar olur, yeni değerler onunla şifrelenir.
Index(
    "uq_tbl_data_keys_active",
    data_keys.c.status,
    unique=True,
    postgresql_where=text("status = 'active'"),
)

# Sohbetler. Başlık şifreli durur. workspace_id, created_by ve selected_model_id
# başka servislerin kimlikleridir, bu yüzden FK değiller.
conversations = Table(
    "tbl_conversations",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("workspace_id", UUID(as_uuid=True)),
    Column("trial_session_id", UUID(as_uuid=True)),
    Column("created_by", UUID(as_uuid=True)),
    Column("title_encrypted", LargeBinary, nullable=False),
    Column("title_key_id", Text, ForeignKey("tbl_data_keys.id"), nullable=False),
    Column("selection_mode", Text, nullable=False, server_default="auto"),
    Column("selected_model_id", UUID(as_uuid=True)),
    Column("web_search", Boolean, nullable=False, server_default=true()),
    _timestamp("created_at"),
    _timestamp("updated_at"),
    # Bir kopya eski bölümü özetliyor, öbürleri beklesin (ADR 0020). İş bitince boşalır.
    Column("summary_started_at", DateTime(timezone=True)),
    # Kullanıcı "Topla" dedi. Süren iş bitince özetler sohbet dolmadan kullanılır.
    Column("summary_use_now", Boolean, nullable=False, server_default=false()),
    # İkisi birlikte dolar: kullanıcı ne zaman sildi, kalıcı silme ne zaman yapılacak.
    Column("deleted_at", DateTime(timezone=True)),
    Column("purge_after", DateTime(timezone=True)),
    CheckConstraint("workspace_id IS NOT NULL OR trial_session_id IS NOT NULL", name="owner"),
    CheckConstraint("(workspace_id IS NULL) = (created_by IS NULL)", name="created_by"),
    CheckConstraint("(deleted_at IS NULL) = (purge_after IS NULL)", name="purge_after"),
    CheckConstraint("selection_mode IN ('auto', 'manual')", name="selection_mode"),
    CheckConstraint(
        "(selection_mode = 'manual') = (selected_model_id IS NOT NULL)", name="selected_model"
    ),
)
# Sohbet listesi: bu alanın silinmemiş sohbetleri, en yeniden eskiye.
Index(
    "ix_tbl_conversations_list",
    conversations.c.workspace_id,
    conversations.c.updated_at.desc(),
    postgresql_where=text("deleted_at IS NULL"),
)
# Temizlik görevi: kalıcı silinme zamanı gelenler.
Index(
    "ix_tbl_conversations_purge_after",
    conversations.c.purge_after,
    postgresql_where=text("purge_after IS NOT NULL"),
)
# Misafirin sohbeti ve üyelikten sonra hesaba bağlama.
Index(
    "ix_tbl_conversations_trial_session_id",
    conversations.c.trial_session_id,
    postgresql_where=text("trial_session_id IS NOT NULL"),
)

# Mesajlar. Kullanıcı mesajı ve ona verilen cevaplar aynı seq'i taşır.
# Yeniden üretilen cevap aynı seq'te yeni bir variant'tır.
# Metin burada değil, tbl_message_contents tablosundadır.
messages = Table(
    "tbl_messages",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "conversation_id", UUID(as_uuid=True), ForeignKey("tbl_conversations.id"), nullable=False
    ),
    Column("seq", Integer, nullable=False),
    Column("variant", Integer, nullable=False, server_default="1"),
    Column("role", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("error_code", Text),
    Column("finish_reason", Text),
    Column("model_id", UUID(as_uuid=True)),
    Column("selection_mode", Text),
    Column("requested_model_id", UUID(as_uuid=True)),
    Column("task_type", Text),
    Column("classifier_version", Text),
    Column("fallback_from_model_id", UUID(as_uuid=True)),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("reservation_id", UUID(as_uuid=True)),
    Column("media_job_id", UUID(as_uuid=True)),
    # Görsel sırasının ayarları, sorunun ve cevabın ikisinde de durur. Metin sırasında boştur.
    Column("image_aspect", Text),
    Column("image_quality", Text),
    # Kullanıcının mesajına yazdığı boyut, piksel (ADR 0022).
    Column("image_width", Integer),
    Column("image_height", Integer),
    _timestamp("created_at"),
    Column("completed_at", DateTime(timezone=True)),
    Column("cancel_requested_at", DateTime(timezone=True)),
    UniqueConstraint("conversation_id", "seq", "role", "variant"),
    CheckConstraint("role IN ('user', 'assistant')", name="role"),
    CheckConstraint(
        "status IN ('pending', 'streaming', 'completed', 'failed', 'cancelled')", name="status"
    ),
    CheckConstraint(
        "finish_reason IN ('stop', 'length', 'cancelled', 'content_filter')", name="finish_reason"
    ),
    CheckConstraint("selection_mode IN ('auto', 'manual', 'trial')", name="selection_mode"),
    CheckConstraint("role <> 'user' OR status = 'completed'", name="user_status"),
    CheckConstraint("role <> 'user' OR variant = 1", name="user_variant"),
    CheckConstraint(
        "(role = 'assistant') = (selection_mode IS NOT NULL)"
        " AND (role = 'assistant') = (classifier_version IS NOT NULL)",
        name="assistant_selection",
    ),
    # IS NOT DISTINCT FROM: selection_mode boşken de "manual değil" desin.
    # Düz = NULL verirdi, PostgreSQL de sonucu NULL olan bir CHECK'i geçmiş sayar.
    CheckConstraint(
        "(selection_mode IS NOT DISTINCT FROM 'manual') = (requested_model_id IS NOT NULL)",
        name="requested_model",
    ),
    CheckConstraint("(status = 'failed') = (error_code IS NOT NULL)", name="error_code"),
    CheckConstraint(
        "image_aspect IN ('square', 'landscape', 'portrait', 'wide', 'tall')", name="image_aspect"
    ),
    CheckConstraint("image_quality IN ('low', 'medium')", name="image_quality"),
    CheckConstraint("(image_aspect IS NULL) = (image_quality IS NULL)", name="image_options"),
    CheckConstraint("(image_width IS NULL) = (image_height IS NULL)", name="image_size"),
    CheckConstraint("image_width > 0 AND image_height > 0", name="image_size_positive"),
    CheckConstraint("image_width IS NULL OR image_aspect IS NOT NULL", name="image_size_options"),
    # Görsel cevabının işi vardır, metin cevabının yoktur.
    CheckConstraint(
        "role <> 'assistant' OR (media_job_id IS NULL) = (image_aspect IS NULL)",
        name="image_answer",
    ),
    # Boş sayılar bu kuralı geçer, cevap bitmeden token sayısı bilinmez.
    CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="tokens_not_negative"),
)
# Bir sohbette aynı anda tek cevap akar.
Index(
    "uq_tbl_messages_open_answer",
    messages.c.conversation_id,
    unique=True,
    postgresql_where=text("role = 'assistant' AND status IN ('pending', 'streaming')"),
)
# Bekçi görev: süresi geçtiği hâlde bitmemiş cevaplar.
Index(
    "ix_tbl_messages_open",
    messages.c.created_at,
    postgresql_where=text("status IN ('pending', 'streaming')"),
)

# Mesaj içerikleri, şifreli. key_id hangi veri anahtarıyla şifrelendiğini söyler.
message_contents = Table(
    "tbl_message_contents",
    metadata,
    Column("message_id", UUID(as_uuid=True), ForeignKey("tbl_messages.id"), primary_key=True),
    Column("body_encrypted", LargeBinary, nullable=False),
    Column("key_id", Text, ForeignKey("tbl_data_keys.id"), nullable=False),
)

# Uzun sohbetin eski bölümlerinin özetleri, şifreli (ADR 0020). Her satır from_seq'ten to_seq'e
# kadarki sıraların özetidir. activated_at boşsa özet hazır bekliyor, henüz kullanılmıyor.
conversation_summaries = Table(
    "tbl_conversation_summaries",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "conversation_id", UUID(as_uuid=True), ForeignKey("tbl_conversations.id"), nullable=False
    ),
    Column("from_seq", Integer, nullable=False),
    Column("to_seq", Integer, nullable=False),
    Column("body_encrypted", LargeBinary, nullable=False),
    Column("key_id", Text, ForeignKey("tbl_data_keys.id"), nullable=False),
    _timestamp("created_at"),
    Column("activated_at", DateTime(timezone=True)),
    UniqueConstraint("conversation_id", "from_seq"),
    CheckConstraint("from_seq >= 1 AND to_seq >= from_seq", name="seq_range"),
)

# Kullanıcının beğendiği ve beğenmediği cevaplar. Seçimini geri alırsa satır silinir.
message_ratings = Table(
    "tbl_message_ratings",
    metadata,
    Column("message_id", UUID(as_uuid=True), ForeignKey("tbl_messages.id"), primary_key=True),
    Column("rating", Text, nullable=False),
    _timestamp("rated_at"),
    CheckConstraint("rating IN ('like', 'dislike')", name="rating"),
)

# Kullanıcının şikâyet ettiği cevaplar. Not kullanıcının kendi cümlesidir, bu yüzden şifrelidir.
message_reports = Table(
    "tbl_message_reports",
    metadata,
    Column("message_id", UUID(as_uuid=True), ForeignKey("tbl_messages.id"), primary_key=True),
    Column("reason", Text, nullable=False),
    Column("note_encrypted", LargeBinary),
    Column("note_key_id", Text, ForeignKey("tbl_data_keys.id")),
    _timestamp("created_at"),
    CheckConstraint(
        "reason IN ('inaccurate', 'harmful', 'offensive', 'illegal', 'refused', 'other')",
        name="reason",
    ),
    # Bir yönetici ne zaman baktı. Kimin baktığı tbl_audit_logs'tadır.
    Column("reviewed_at", DateTime(timezone=True)),
    CheckConstraint("(note_encrypted IS NULL) = (note_key_id IS NULL)", name="note"),
    Index(None, "created_at", "message_id"),
)

# Görsel cevabının dosyaları (ADR 0015). Dosya numarası içerik değildir, şifresiz durur. Böylece
# olayı işleyen chat-worker'ın ana anahtara ihtiyacı olmaz.
message_media_files = Table(
    "tbl_message_media_files",
    metadata,
    Column("message_id", UUID(as_uuid=True), ForeignKey("tbl_messages.id"), primary_key=True),
    Column("file_id", UUID(as_uuid=True), primary_key=True),
    # Dosyaların olaydaki sırası, 0'dan başlar.
    Column("position", Integer, nullable=False),
    # Ölçü piksel. Kullanıcının eklediği görselde dolu, üretilen görselde boştur.
    Column("width", Integer),
    Column("height", Integer),
    _timestamp("created_at"),
    UniqueConstraint("message_id", "position"),
    CheckConstraint("position >= 0", name="position"),
    CheckConstraint("(width IS NULL) = (height IS NULL)", name="size"),
    CheckConstraint("width > 0 AND height > 0", name="size_positive"),
)

# İstemcinin gönderdiği Idempotency-Key'ler. Aynı istek tekrar gelirse yeni cevap
# üretilmez, message_id'deki cevap döner. scope_id üyede workspace_id, misafirde
# trial_session_id'dir.
idempotency_keys = Table(
    "tbl_idempotency_keys",
    metadata,
    Column("scope_id", UUID(as_uuid=True), primary_key=True),
    Column("key", UUID(as_uuid=True), primary_key=True),
    # Hash mesajın metninden de üretilir, bu yüzden metin gibi şifrelidir.
    Column("request_hash_encrypted", LargeBinary, nullable=False),
    Column("key_id", Text, ForeignKey("tbl_data_keys.id"), nullable=False),
    Column("message_id", UUID(as_uuid=True), nullable=False),
    _timestamp("created_at"),
)

# Misafirin mesaj sınırı. Tek satırlıktır, başlangıç değerini migration yazar.
guest_settings = Table(
    "tbl_guest_settings",
    metadata,
    # Yalnızca true olabilir, bu yüzden ikinci bir satır yazılamaz.
    Column("id", Boolean, primary_key=True, server_default=true()),
    Column("max_characters", Integer, nullable=False),
    CheckConstraint("id", name="single_row"),
    CheckConstraint("max_characters BETWEEN 500 AND 10000", name="max_characters"),
)

# Yönetici işlemlerinin kaydı (ADR 0008). Tanımı libs/platform'da.
audit_logs = audit_logs_table(metadata)

# Giden olaylar (message.completed, message.failed). Tanımı libs/platform'da,
# bütün servislerde aynı. Olayı iş verisiyle aynı transaction'da write_event yazar.
outbox = outbox_table(metadata)

# İşlenmiş olayların kimlikleri. Tanımı libs/platform'da, bütün servislerde aynı.
processed_events = processed_events_table(metadata)

# Silinmiş hesapların çalışma alanları. Tanımı libs/platform'da.
deleted_accounts = deleted_accounts_table(metadata)
