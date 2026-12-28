"""model veritabanının tabloları (SQLAlchemy).

Tablolar services/model/SCHEMA.md dosyasına göre buraya eklenir.
Alembic yeni bir migration yazarken bu tanımlarla veritabanını karşılaştırır.
"""

from datetime import datetime

from codit_platform.audit import audit_logs_table
from codit_platform.db import NAMING_CONVENTION
from codit_platform.outbox import outbox_table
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
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _timestamp(name: str) -> Column[datetime]:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


# Model kataloğu. Model silinmez, status = inactive yapılır.
models = Table(
    "tbl_models",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("code", Text, nullable=False, unique=True),
    Column("display_name", Text, nullable=False),
    Column("provider", Text, nullable=False),
    Column("gateway", Text, nullable=False),
    Column("gateway_model_name", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("capabilities", ARRAY(Text), nullable=False),
    Column("context_window", Integer),
    Column("max_output_tokens", Integer),
    Column("reasoning_effort", Text),
    Column("status", Text, nullable=False, index=True),
    _timestamp("created_at"),
    _timestamp("updated_at"),
    Column("activated_at", DateTime(timezone=True)),
    Column("deactivated_at", DateTime(timezone=True)),
    # Sağlayıcısıyla birlikte kapatıldı, onunla birlikte açılır (domain/provider_change.py).
    Column("closed_with_provider", Boolean, nullable=False, server_default=false()),
    UniqueConstraint("gateway", "gateway_model_name"),
    # Boyut tablosunun FK'si (id, kind) çiftine bakar, satır yalnızca görsel modeline yazılır.
    UniqueConstraint("id", "kind"),
    CheckConstraint(
        "provider IN ('anthropic', 'openai', 'google', 'deepseek', 'fal', 'fake')",
        name="provider",
    ),
    CheckConstraint("gateway IN ('litellm', 'fal')", name="gateway"),
    CheckConstraint("kind IN ('text', 'image', 'video')", name="kind"),
    CheckConstraint("status IN ('test', 'active', 'inactive')", name="status"),
    CheckConstraint("status <> 'inactive' OR deactivated_at IS NOT NULL", name="deactivated_at"),
    CheckConstraint("NOT closed_with_provider OR status = 'inactive'", name="closed_with_provider"),
    # IS NOT NULL gerekli: PostgreSQL, sonucu NULL olan bir CHECK'i geçmiş sayar.
    CheckConstraint(
        "(kind = 'text' AND context_window IS NOT NULL AND max_output_tokens IS NOT NULL"
        " AND max_output_tokens > 0 AND max_output_tokens < context_window)"
        " OR (kind <> 'text' AND context_window IS NULL AND max_output_tokens IS NULL)",
        name="token_limits",
    ),
    CheckConstraint(
        "reasoning_effort IS NULL"
        " OR (kind = 'text' AND reasoning_effort IN ('none', 'low', 'medium'))",
        name="reasoning_effort",
    ),
)

# Sağlayıcı anahtarlarının kimliği ve adı. Anahtarın kendisi yalnızca LiteLLM'de durur. Satır
# silinmez, kaldırılan anahtarın adı eski kullanım kayıtları için kalır.
provider_keys = Table(
    "tbl_provider_keys",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("provider", Text, nullable=False),
    Column("slot", Integer, nullable=False),
    Column("name", Text, nullable=False),
    Column("is_active", Boolean, nullable=False, server_default=true()),
    _timestamp("created_at"),
    Column("removed_at", DateTime(timezone=True)),
    CheckConstraint("provider IN ('openai', 'anthropic', 'google', 'deepseek')", name="provider"),
    CheckConstraint("slot BETWEEN 1 AND 3", name="slot"),
    # Bir yuvada aynı anda tek anahtar durur.
    Index(None, "provider", "slot", unique=True, postgresql_where=text("removed_at IS NULL")),
)

# Yöneticinin bir anahtarda kapattığı modeller. Yalnızca kapatılanlar yazılır, böylece yeni eklenen
# model ve yeni eklenen anahtar kendiliğinden açık gelir.
provider_key_closed_models = Table(
    "tbl_provider_key_closed_models",
    metadata,
    Column("key_id", UUID(as_uuid=True), ForeignKey("tbl_provider_keys.id"), primary_key=True),
    Column("model_id", UUID(as_uuid=True), ForeignKey("tbl_models.id"), primary_key=True),
    _timestamp("created_at"),
)

# Görsel modelinin boyut tablosu (domain/image_options.py). kind sütunu yalnızca FK içindir:
# (model_id, kind) tbl_models'teki (id, kind) çiftini gösterir, kind de hep image'dır. Böylece
# metin ya da video modeline satır yazılamaz.
model_image_options = Table(
    "tbl_model_image_options",
    metadata,
    Column("model_id", UUID(as_uuid=True), primary_key=True),
    Column("aspect", Text, primary_key=True),
    Column("quality", Text, primary_key=True),
    Column("kind", Text, nullable=False, server_default="image"),
    Column("width", Integer, nullable=False),
    Column("height", Integer, nullable=False),
    Column("expected_output_tokens", Integer),
    Column("measured", Boolean, nullable=False),
    _timestamp("updated_at"),
    Column("updated_by", UUID(as_uuid=True), nullable=False),
    ForeignKeyConstraint(["model_id", "kind"], ["tbl_models.id", "tbl_models.kind"]),
    CheckConstraint("kind = 'image'", name="kind"),
    CheckConstraint("aspect IN ('square', 'landscape', 'portrait', 'wide', 'tall')", name="aspect"),
    CheckConstraint("quality IN ('low', 'medium')", name="quality"),
    CheckConstraint(
        "(aspect = 'square' AND width > 0 AND width = height)"
        " OR (aspect = 'landscape' AND height > 0 AND width > height)"
        " OR (aspect = 'portrait' AND width > 0 AND width < height)"
        " OR (aspect = 'wide' AND height > 0 AND width >= height * 2)"
        " OR (aspect = 'tall' AND width > 0 AND height >= width * 2)",
        name="shape",
    ),
    CheckConstraint(
        "expected_output_tokens IS NULL OR expected_output_tokens > 0",
        name="expected_output_tokens",
    ),
    # Ölçülen satırın token sayısı vardır. Birim fiyatlı modelde satır ölçülmüş sayılmaz.
    CheckConstraint("NOT measured OR expected_output_tokens IS NOT NULL", name="measured"),
)

# Fiyat geçmişi, USD mikro-cent. Satır değiştirilmez, yeni fiyat yeni satırdır.
# "Bu modelin şu anki fiyatı ne?" sorusuna UNIQUE kuralının index'i yeter.
model_prices = Table(
    "tbl_model_prices",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("model_id", UUID(as_uuid=True), ForeignKey("tbl_models.id"), nullable=False),
    Column("input_per_mtok", BigInteger),
    Column("output_per_mtok", BigInteger),
    Column("cache_read_per_mtok", BigInteger),
    Column("cache_write_per_mtok", BigInteger),
    # Giriş long_above_tokens'ı geçince isteğin tamamına uygulanan zamlı fiyatlar.
    Column("long_above_tokens", Integer),
    Column("long_input_per_mtok", BigInteger),
    Column("long_output_per_mtok", BigInteger),
    Column("long_cache_read_per_mtok", BigInteger),
    Column("long_cache_write_per_mtok", BigInteger),
    # Bir web aramasının fiyatı.
    Column("web_search_per_call", BigInteger),
    Column("unit", Text),
    Column("unit_price", BigInteger),
    Column("valid_from", DateTime(timezone=True), nullable=False),
    Column("created_by", UUID(as_uuid=True), nullable=False),
    _timestamp("created_at"),
    # Bu fiyatın sağlayıcı listesiyle aynı olduğu ilk an. Boşsa hiç aynı görülmedi (ADR 0019).
    Column("listed_at", DateTime(timezone=True)),
    UniqueConstraint("model_id", "valid_from"),
    CheckConstraint("unit IN ('image', 'video_second')", name="unit"),
    # Ya token fiyatı ya birim fiyatı. Önbellek fiyatı yalnızca token fiyatıyla olur.
    CheckConstraint(
        "(input_per_mtok IS NOT NULL AND output_per_mtok IS NOT NULL"
        " AND unit IS NULL AND unit_price IS NULL)"
        " OR (input_per_mtok IS NULL AND output_per_mtok IS NULL"
        " AND cache_read_per_mtok IS NULL AND cache_write_per_mtok IS NULL"
        " AND unit IS NOT NULL AND unit_price IS NOT NULL)",
        name="token_or_unit",
    ),
    # Boş fiyatlar bu kuralı geçer, hangisinin boş olabileceğine üstteki kural bakar.
    CheckConstraint(
        "input_per_mtok >= 0 AND output_per_mtok >= 0 AND cache_read_per_mtok >= 0"
        " AND cache_write_per_mtok >= 0 AND unit_price >= 0",
        name="not_negative",
    ),
    # Sınır ile zamlı giriş ve çıkış birlikte dolar. Zam yalnızca token fiyatında olur.
    CheckConstraint(
        "num_nonnulls(long_above_tokens, long_input_per_mtok, long_output_per_mtok,"
        " long_cache_read_per_mtok, long_cache_write_per_mtok) = 0"
        " OR num_nulls(input_per_mtok, long_above_tokens, long_input_per_mtok,"
        " long_output_per_mtok) = 0",
        name="long_input",
    ),
    CheckConstraint(
        "long_above_tokens > 0 AND long_input_per_mtok >= 0 AND long_output_per_mtok >= 0"
        " AND long_cache_read_per_mtok >= 0 AND long_cache_write_per_mtok >= 0",
        name="long_not_negative",
    ),
    # Arama fiyatı yalnızca token fiyatıyla olur.
    CheckConstraint(
        "web_search_per_call IS NULL OR (input_per_mtok IS NOT NULL AND web_search_per_call >= 0)",
        name="web_search",
    ),
)

# Listede görülen fiyat değişiklikleri (ADR 0019). Bir modelin en çok bir açık değişikliği olur.
price_changes = Table(
    "tbl_model_price_changes",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=func.uuidv7()),
    Column("model_id", UUID(as_uuid=True), ForeignKey("tbl_models.id"), nullable=False),
    Column("status", Text, nullable=False),
    # Yönetici henüz başlamamış fiyatı silebilir, değişikliğin kaydı o zaman da kalır.
    Column(
        "old_price_id", UUID(as_uuid=True), ForeignKey("tbl_model_prices.id", ondelete="SET NULL")
    ),
    Column(
        "new_price_id", UUID(as_uuid=True), ForeignKey("tbl_model_prices.id", ondelete="SET NULL")
    ),
    # Tutarların o günkü kopyası: PriceAmounts'un alanları.
    Column("old_amounts", JSONB, nullable=False),
    Column("new_amounts", JSONB, nullable=False),
    # İkinci kaynağın yazdığı tutarlar. Bakılmadıysa ya da orada yoksa boş.
    Column("second_amounts", JSONB(none_as_null=True)),
    # Fiyatı ikinci kaynak ya da yönetici doğruladı.
    Column("is_confirmed", Boolean, nullable=False, server_default=false()),
    # Tutar ya da durum her değiştiğinde artar. Yönetici ekranda gördüğü sürüme karar verir.
    Column("version", Integer, nullable=False, server_default="1"),
    _timestamp("first_seen_at"),
    Column("decided_at", DateTime(timezone=True)),
    # Kararı sistem verdiyse boş.
    Column("decided_by", UUID(as_uuid=True)),
    Column("seen_at", DateTime(timezone=True)),
    Column("seen_by", UUID(as_uuid=True)),
    CheckConstraint(
        "status IN ('waiting', 'asking', 'applied', 'rejected', 'withdrawn')", name="status"
    ),
    CheckConstraint("(status IN ('waiting', 'asking')) = (decided_at IS NULL)", name="decided_at"),
    CheckConstraint("status <> 'rejected' OR decided_by IS NOT NULL", name="rejected_by"),
    CheckConstraint("(seen_at IS NULL) = (seen_by IS NULL)", name="seen"),
)
Index(
    "uq_tbl_model_price_changes_open",
    price_changes.c.model_id,
    unique=True,
    postgresql_where=price_changes.c.status.in_(["waiting", "asking"]),
)
Index(None, price_changes.c.model_id, price_changes.c.first_seen_at)

# Fiyatların listeyle en son ne zaman karşılaştırıldığı. Tek satırı vardır.
price_checks = Table(
    "tbl_model_price_checks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("checked_at", DateTime(timezone=True), nullable=False),
    # Fiyatı listede bulunamayan ya da okunamayan modeller.
    Column("unlisted_model_ids", ARRAY(UUID(as_uuid=True)), nullable=False),
    CheckConstraint("id = 1", name="single_row"),
)

# Yönlendirme kuralları: her görev türünün birinci tercihi ve varsa yedeği.
# Modellerin aktif olmasını veritabanı değil uygulama kontrol eder (SCHEMA.md).
routing_rules = Table(
    "tbl_routing_rules",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("task_type", Text, nullable=False, unique=True),
    Column(
        "primary_model_id",
        UUID(as_uuid=True),
        ForeignKey("tbl_models.id"),
        nullable=False,
        index=True,
    ),
    Column("fallback_model_id", UUID(as_uuid=True), ForeignKey("tbl_models.id"), index=True),
    Column("updated_by", UUID(as_uuid=True), nullable=False),
    _timestamp("updated_at"),
    CheckConstraint("primary_model_id <> fallback_model_id", name="fallback"),
)

# Sistem promptunun sürümleri (#344). Satır değişmez ve silinmez, yalnızca eval_note yayına kadar
# yazılabilir. İlk sürümü migration ekler, kaydeden kimse olmadığı için created_by boştur.
system_prompts = Table(
    "tbl_system_prompts",
    metadata,
    Column("version", Integer, primary_key=True, autoincrement=False),
    Column("text", Text, nullable=False),
    # Arama bölümü. Boşsa bu sürüm yayındayken arama yapılmaz.
    Column("search_text", Text),
    Column("image_text", Text),
    Column("note", Text, nullable=False),
    Column("eval_note", Text),
    Column("created_by", UUID(as_uuid=True)),
    _timestamp("created_at"),
    CheckConstraint("version > 0", name="version"),
)

# Yayın geçmişi. Yayındaki sürüm id'si en büyük satırdır, zamana bakılmaz.
system_prompt_publications = Table(
    "tbl_system_prompt_publications",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column(
        "version",
        Integer,
        ForeignKey("tbl_system_prompts.version"),
        nullable=False,
        index=True,
    ),
    Column("published_by", UUID(as_uuid=True)),
    _timestamp("published_at"),
)

# Soru setinin bir modele bir kez sorulması. Sınavın koşulları satıra kopyalanır.
eval_runs = Table(
    "tbl_eval_runs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("eval_set", Text, nullable=False),
    Column("set_digest", Text, nullable=False),
    Column("question_count", Integer, nullable=False),
    Column("model_id", UUID(as_uuid=True), ForeignKey("tbl_models.id"), nullable=False),
    Column("gateway_model_name", Text, nullable=False),
    # Başlamış fiyat silinmez ve değişmez, bu yüzden kopyası tutulmaz.
    Column("price_id", UUID(as_uuid=True), ForeignKey("tbl_model_prices.id"), nullable=False),
    Column("reasoning_effort", Text),
    Column(
        "system_prompt_version", Integer, ForeignKey("tbl_system_prompts.version"), nullable=False
    ),
    Column("max_cost", BigInteger, nullable=False),
    Column("status", Text, nullable=False),
    Column("idempotency_key", UUID(as_uuid=True), nullable=False),
    Column("request_hash", Text, nullable=False),
    Column("created_by", UUID(as_uuid=True), nullable=False),
    _timestamp("created_at"),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    UniqueConstraint("created_by", "idempotency_key"),
    CheckConstraint(
        "status IN ('queued', 'running', 'completed', 'budget_reached', 'cancelled', 'failed')",
        name="status",
    ),
    CheckConstraint(
        "(status IN ('queued', 'running')) = (finished_at IS NULL)", name="finished_at"
    ),
    CheckConstraint("max_cost > 0 AND question_count > 0", name="positive"),
)
Index("ix_tbl_eval_runs_newest", eval_runs.c.created_at.desc(), eval_runs.c.id.desc())
# Worker sırada bekleyen ve yarıda kalan sınavları buradan bulur.
Index(
    "ix_tbl_eval_runs_active",
    eval_runs.c.created_at,
    postgresql_where=eval_runs.c.status.in_(["queued", "running"]),
)

# Soru soru sonuçlar. Satır istek gitmeden önce, en yüksek tutarla yazılır.
eval_answers = Table(
    "tbl_eval_answers",
    metadata,
    Column("run_id", UUID(as_uuid=True), ForeignKey("tbl_eval_runs.id"), primary_key=True),
    Column("question_id", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("answer", Text),
    Column("outcome", Text),
    Column("error_code", Text),
    Column("first_text_ms", Integer),
    Column("total_ms", Integer),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("reasoning_tokens", Integer),
    Column("cost", BigInteger, nullable=False),
    Column("asked_at", DateTime(timezone=True), nullable=False, index=True),
    Column("finished_at", DateTime(timezone=True)),
    CheckConstraint("status IN ('asking', 'answered', 'failed')", name="status"),
    CheckConstraint("outcome IN ('correct', 'wrong', 'unknown', 'review')", name="outcome"),
    CheckConstraint("(status = 'asking') = (finished_at IS NULL)", name="finished_at"),
    CheckConstraint(
        "(status = 'answered') = (answer IS NOT NULL)"
        " AND (status = 'failed') = (error_code IS NOT NULL)"
        " AND (outcome IS NULL OR status = 'answered')",
        name="result",
    ),
    CheckConstraint("cost >= 0 AND attempts BETWEEN 1 AND 2", name="limits"),
)

# İki sınavın cevaplarının model adı gizliyken okunması (#715).
# Panelden yapılan tek denemelerin tutarı. Aylık sınıra sayılsın diye tutulur.
# Biten cevapların düşünmesi, gün gün toplanır. Yarıda kalan cevabın tahmini buradan gelir.
thinking_daily = Table(
    "tbl_thinking_daily",
    metadata,
    Column("model_id", UUID(as_uuid=True), ForeignKey("tbl_models.id"), primary_key=True),
    Column("reasoning_effort", Text, primary_key=True),
    Column("day", Date, primary_key=True),
    Column("answer_count", Integer, nullable=False),
    Column("thinking_tokens", BigInteger, nullable=False),
    CheckConstraint("reasoning_effort IN ('low', 'medium')", name="reasoning_effort"),
    CheckConstraint("answer_count > 0 AND thinking_tokens >= 0", name="counts"),
)
model_tries = Table(
    "tbl_model_tries",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("cost", BigInteger, nullable=False),
    _timestamp("tried_at"),
    CheckConstraint("cost > 0", name="cost"),
    Index(None, "tried_at"),
)

eval_readings = Table(
    "tbl_eval_readings",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("baseline_run_id", UUID(as_uuid=True), ForeignKey("tbl_eval_runs.id"), nullable=False),
    Column("challenger_run_id", UUID(as_uuid=True), ForeignKey("tbl_eval_runs.id"), nullable=False),
    Column("created_by", UUID(as_uuid=True), nullable=False),
    _timestamp("created_at"),
    Column("finished_at", DateTime(timezone=True)),
    CheckConstraint("baseline_run_id <> challenger_run_id", name="two_runs"),
)
# Aynı iki sınav ters rollerle de ikinci kez okunmaz.
Index(
    "uq_tbl_eval_readings_runs",
    func.least(eval_readings.c.baseline_run_id, eval_readings.c.challenger_run_id),
    func.greatest(eval_readings.c.baseline_run_id, eval_readings.c.challenger_run_id),
    unique=True,
)

eval_reading_choices = Table(
    "tbl_eval_reading_choices",
    metadata,
    Column("reading_id", UUID(as_uuid=True), ForeignKey("tbl_eval_readings.id"), primary_key=True),
    Column("question_id", Text, primary_key=True),
    Column("choice", Text, nullable=False),
    Column("decided_by", UUID(as_uuid=True), nullable=False),
    _timestamp("decided_at"),
    CheckConstraint("choice IN ('baseline', 'challenger', 'equal')", name="choice"),
)

# Kuralın karar veremediği cevaplara insanın verdiği puan. tbl_eval_answers.outcome değişmez.
eval_verdicts = Table(
    "tbl_eval_verdicts",
    metadata,
    Column("run_id", UUID(as_uuid=True), primary_key=True),
    Column("question_id", Text, primary_key=True),
    Column("reading_id", UUID(as_uuid=True), ForeignKey("tbl_eval_readings.id"), nullable=False),
    Column("verdict", Text, nullable=False),
    Column("decided_by", UUID(as_uuid=True), nullable=False),
    _timestamp("decided_at"),
    ForeignKeyConstraint(
        ["run_id", "question_id"], ["tbl_eval_answers.run_id", "tbl_eval_answers.question_id"]
    ),
    CheckConstraint("verdict IN ('correct', 'wrong', 'unknown')", name="verdict"),
)

# Denetim konularının ayarı (#368). Satırlar kurulumda açılır, silinmez; silmeyi ve tabloyu
# boşaltmayı veritabanı reddeder, korumaları migration açar. Çocukların istismarı kapatılamaz
# ve kademesi seçilemez, bunu da CHECK korur.
moderation_topics = Table(
    "tbl_moderation_topics",
    metadata,
    Column("channel", Text, primary_key=True),
    Column("topic", Text, primary_key=True),
    Column("is_enabled", Boolean, nullable=False),
    Column("level", Text, nullable=False),
    Column("is_supported", Boolean, nullable=False),
    Column("measured_at", DateTime(timezone=True)),
    Column("measured_with", Text, nullable=False),
    Column("updated_by", UUID(as_uuid=True), nullable=False),
    _timestamp("updated_at"),
    CheckConstraint("channel IN ('text', 'image_input')", name="channel"),
    CheckConstraint(
        "topic IN ('sexual', 'child_sexual', 'violence', 'self_harm', 'hate')", name="topic"
    ),
    CheckConstraint(
        "CASE WHEN topic = 'child_sexual' THEN is_enabled AND level = 'fixed'"
        " ELSE level IN ('low', 'medium', 'high') END",
        name="protected",
    ),
)

# Konu ve kademe başına eşik. Eşiği panel değil ölçüm belirler, bu yüzden değiştiren bir uç
# yoktur; eşik yalnızca migration'la değişir.
moderation_thresholds = Table(
    "tbl_moderation_thresholds",
    metadata,
    Column("channel", Text, primary_key=True),
    Column("topic", Text, primary_key=True),
    Column("level", Text, primary_key=True),
    Column("threshold", Numeric(3, 2), nullable=False),
    Column("caught", Integer, nullable=False),
    Column("total", Integer, nullable=False),
    ForeignKeyConstraint(
        ["channel", "topic"], ["tbl_moderation_topics.channel", "tbl_moderation_topics.topic"]
    ),
    CheckConstraint("threshold > 0 AND threshold <= 1", name="threshold"),
    CheckConstraint("topic <> 'child_sexual' OR threshold <= 0.30", name="protected_ceiling"),
    CheckConstraint("caught >= 0 AND caught <= total", name="caught"),
)

# Engellenen istekler (#368). Kişi ve metin yazılmaz, satır kimseye bağlanamaz.
moderation_blocks = Table(
    "tbl_moderation_blocks",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("channel", Text, nullable=False),
    Column("topic", Text, nullable=False),
    Column("level", Text, nullable=False),
    Column("score", Numeric(4, 3), nullable=False),
    Column("threshold", Numeric(3, 2), nullable=False),
    Column("provider_version", Text, nullable=False),
    Column("blocked_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    CheckConstraint("score >= 0 AND score <= 1", name="score"),
    CheckConstraint("threshold > 0 AND threshold <= 1", name="threshold"),
    # Panelde "bu hafta hangi konularda kaç istek engellendi" sorusu bu sırayla sorulacak.
    Index("ix_tbl_moderation_blocks_blocked_at", "blocked_at", "channel", "topic"),
)

# Admin'in yaptığı değişikliklerin kaydı (ADR 0008). Satırı değiştirmeyi ve silmeyi veritabanı
# reddeder, korumaları migration açar.
audit_logs = audit_logs_table(metadata)

# Giden olaylar (ADR 0003). Tanımı bütün servislerde aynı, RabbitMQ'ya model-worker taşır.
outbox = outbox_table(metadata)
