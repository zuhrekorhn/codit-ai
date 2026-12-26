"""usage veritabanının tabloları (SQLAlchemy).

Tablolar services/usage/SCHEMA.md dosyasına göre buraya eklenir.
Alembic yeni bir migration yazarken bu tanımlarla veritabanını karşılaştırır.
"""

from datetime import datetime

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
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

from usage_service.domain.usage_record import ADMIN_WORKSPACE_ID

metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _now(name: str) -> Column[datetime]:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


_TEXT_FIELDS = "num_nonnulls(input_tokens, output_tokens, input_per_mtok, output_per_mtok)"
_UNIT_FIELDS = "num_nonnulls(unit, unit_count, unit_price)"

# Ham kullanım kayıtları: biten her istek için bir satır. Satırlar değiştirilmez,
# yalnızca hesap silinince kimlikleri sabit bir değere çevrilir (adapters/deleted_accounts.py).
# Tutarlar USD mikro-cent. Kimlikler başka servislerindir, bu yüzden FK değiller.
usage_records = Table(
    "tbl_usage_records",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("source", Text, nullable=False),
    Column("ref_id", UUID(as_uuid=True), nullable=False),
    Column("workspace_id", UUID(as_uuid=True)),
    Column("user_id", UUID(as_uuid=True)),
    Column("trial_session_id", UUID(as_uuid=True)),
    Column("model_id", UUID(as_uuid=True)),
    Column("status", Text, nullable=False),
    Column("error_code", Text),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("unit", Text),
    Column("unit_count", Integer),
    Column("input_per_mtok", BigInteger),
    Column("output_per_mtok", BigInteger),
    Column("unit_price", BigInteger),
    Column("cost", BigInteger, nullable=False),
    Column("latency_ms", Integer),
    Column("cached_input_tokens", Integer),
    Column("cache_write_tokens", Integer),
    Column("cache_read_per_mtok", BigInteger),
    Column("cache_write_per_mtok", BigInteger),
    Column("selection_mode", Text),
    Column("requested_model_id", UUID(as_uuid=True)),
    Column("task_type", Text),
    Column("classifier_version", Text),
    Column("fallback_from_model_id", UUID(as_uuid=True)),
    Column("finish_reason", Text),
    Column("usage_estimated", Boolean, nullable=False, server_default=false()),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    _now("recorded_at"),
    Column("system_prompt_version", Text),
    Column("reasoning_effort", Text),
    Column("reasoning_tokens", Integer),
    # cost'un içindedirler. Varsayılanları yok: yazmayı unutan kod hata alır.
    Column("platform_cost", BigInteger, nullable=False),
    Column("estimated_cost", BigInteger, nullable=False),
    Column("cost_notes", ARRAY(Text), nullable=False),
    # Ücreti alınan web aramaları. Ücretleri cost'un içindedir.
    Column("web_search_calls", Integer, nullable=False, server_default="0"),
    Column("web_search_cost", BigInteger, nullable=False, server_default="0"),
    Column("web_search_per_call", BigInteger),
    # Yönetici kaydında tek deneme mi, soru setinin bir sorusu mu? Diğer kayıtlarda boştur.
    Column("purpose", Text),
    # Ölçüm betiğinin verdiği ad.
    Column("run_name", Text),
    # [{key_id, cost}]: cost'un sağlayıcı anahtarlarına bölünmüş hali.
    Column("key_costs", JSONB, nullable=False, server_default="[]"),
    # platform_cost'un yedeğe geçmeden önceki modele ait kısmı.
    Column("fallback_from_cost", BigInteger, nullable=False, server_default="0"),
    UniqueConstraint("source", "ref_id"),
    CheckConstraint("source IN ('chat', 'media', 'admin')", name="source"),
    CheckConstraint("status IN ('completed', 'failed')", name="status"),
    CheckConstraint("workspace_id IS NOT NULL OR trial_session_id IS NOT NULL", name="owner"),
    # Deneme yalnızca yöneticilerin sabit alanına yazılır, o alana da başka kayıt girmez.
    CheckConstraint(
        f"(source = 'admin') = (workspace_id IS NOT DISTINCT FROM '{ADMIN_WORKSPACE_ID}')",
        name="admin",
    ),
    CheckConstraint(
        "(source = 'admin') = (purpose IS NOT NULL)"
        " AND purpose IN ('try', 'eval', 'route', 'summary', 'script')",
        name="purpose",
    ),
    CheckConstraint(
        "(run_name IS NOT NULL) = (purpose IS NOT DISTINCT FROM 'script')", name="run_name"
    ),
    CheckConstraint("status = 'failed' OR model_id IS NOT NULL", name="model"),
    CheckConstraint("(status = 'failed') = (error_code IS NOT NULL)", name="error_code"),
    CheckConstraint("selection_mode IN ('auto', 'manual', 'trial')", name="selection_mode"),
    CheckConstraint(
        "finish_reason IN ('stop', 'length', 'cancelled', 'content_filter')", name="finish_reason"
    ),
    CheckConstraint("unit IN ('image', 'video_second')", name="unit"),
    # Kayıt ya token'la ya birimle ölçülür ve o grubun bütün alanları doludur.
    # Yalnızca hata kaydında ve yönetici denemesinde ikisi de boş olabilir.
    CheckConstraint(
        f"({_TEXT_FIELDS} = 4 AND {_UNIT_FIELDS} = 0)"
        f" OR ({_TEXT_FIELDS} = 0 AND {_UNIT_FIELDS} = 3)"
        f" OR ((status = 'failed' OR source = 'admin')"
        f" AND {_TEXT_FIELDS} = 0 AND {_UNIT_FIELDS} = 0)",
        name="quantity",
    ),
    # LEAST boş değerleri atlar, yalnızca dolu sayılara bakar.
    CheckConstraint(
        "LEAST(input_tokens, output_tokens, unit_count, input_per_mtok, output_per_mtok,"
        " unit_price, cost, latency_ms, cached_input_tokens, cache_write_tokens,"
        " cache_read_per_mtok, cache_write_per_mtok, reasoning_tokens, platform_cost,"
        " estimated_cost) >= 0",
        name="not_negative",
    ),
    CheckConstraint("platform_cost <= cost", name="platform_cost"),
    CheckConstraint("estimated_cost <= cost", name="estimated_cost"),
    CheckConstraint(
        "fallback_from_cost = 0 OR (fallback_from_cost BETWEEN 1 AND platform_cost"
        " AND fallback_from_model_id IS NOT NULL)",
        name="fallback_from_cost",
    ),
    CheckConstraint(
        "web_search_calls >= 0 AND web_search_per_call >= 0"
        " AND web_search_cost >= 0 AND web_search_cost <= cost"
        " AND (web_search_calls = 0) = (web_search_per_call IS NULL)",
        name="web_search",
    ),
)
# Kullanıcı ekranı: bu çalışma alanının son kullanımları.
Index(
    "ix_tbl_usage_records_workspace",
    usage_records.c.workspace_id,
    usage_records.c.occurred_at.desc(),
)
# Bir günün ham kayıtları: özet yeniden hesaplanırken okunur.
Index("ix_tbl_usage_records_occurred_at", usage_records.c.occurred_at)

# Günlük özet: her gün, çalışma alanı ve model için tek satır. Ham kayıttan üretilir.
# workspace_id boşsa satır o günün bütün ücretsiz denemeleridir, ADMIN_WORKSPACE_ID ise
# yöneticilerin denemeleridir ve istek sayısına katılmaz. model_id boşsa model
# seçilmeden oluşan hatalar. Birincil anahtarda boş değer olamaz, bu yüzden ayrı bir id var.
usage_daily = Table(
    "tbl_usage_daily",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("usage_date", Date, nullable=False),
    Column("workspace_id", UUID(as_uuid=True)),
    Column("model_id", UUID(as_uuid=True)),
    Column("request_count", Integer, nullable=False),
    Column("failed_count", Integer, nullable=False),
    Column("input_tokens", BigInteger, nullable=False),
    Column("output_tokens", BigInteger, nullable=False),
    Column("unit_count", BigInteger, nullable=False),
    Column("total_cost", BigInteger, nullable=False),
    Column("platform_cost", BigInteger, nullable=False),
    _now("updated_at"),
    Column("estimated_cost", BigInteger, nullable=False),
    Column("unknown_cost_count", Integer, nullable=False),
    # Tamamlanan görsel ve video istekleri. Token fiyatlı görselde unit_count boş kalır,
    # görsel sayısı buradan gelir.
    Column("media_count", Integer, nullable=False, server_default="0"),
    Column("web_search_calls", Integer, nullable=False, server_default="0"),
    Column("web_search_cost", BigInteger, nullable=False, server_default="0"),
    # Önbellek sayısını sağlayıcının bildirdiği kayıtlar (UsageRecord.cache). İlki bu kayıtların
    # bütün girişidir, okunan token'ların oranı ona göre hesaplanır.
    Column("cacheable_input_tokens", BigInteger, nullable=False, server_default="0"),
    Column("cached_input_tokens", BigInteger, nullable=False, server_default="0"),
    Column("cache_write_tokens", BigInteger, nullable=False, server_default="0"),
    # Eksi olabilir: önbelleğe yazılan ama sonra okunmayan metin ek maliyettir.
    Column("cache_saving", BigInteger, nullable=False, server_default="0"),
    # NULLS NOT DISTINCT: boş kimlikler de birbirinin aynısı sayılır, yoksa her deneme
    # isteği kendi özet satırını açardı.
    UniqueConstraint("usage_date", "workspace_id", "model_id", postgresql_nulls_not_distinct=True),
    CheckConstraint("failed_count <= request_count", name="failed_count"),
    CheckConstraint("platform_cost <= total_cost", name="platform_cost"),
    CheckConstraint("estimated_cost <= total_cost", name="estimated_cost"),
    CheckConstraint(
        "web_search_calls >= 0 AND web_search_cost >= 0 AND web_search_cost <= total_cost",
        name="web_search",
    ),
    CheckConstraint(
        "LEAST(cacheable_input_tokens, cached_input_tokens, cache_write_tokens) >= 0",
        name="cache_tokens",
    ),
    # Sohbet özeti istek sayılmaz ama tutarı eksik kalabilir, o yüzden yönetici satırı ayrıdır.
    CheckConstraint(
        "unknown_cost_count <= request_count"
        f" OR workspace_id IS NOT DISTINCT FROM '{ADMIN_WORKSPACE_ID}'",
        name="unknown_cost_count",
    ),
    CheckConstraint(
        "media_count >= 0 AND media_count <= request_count - failed_count", name="media_count"
    ),
    CheckConstraint(
        "LEAST(request_count, failed_count, input_tokens, output_tokens, unit_count,"
        " total_cost, platform_cost, estimated_cost, unknown_cost_count) >= 0",
        name="not_negative",
    ),
)
# Bir çalışma alanının günlük kullanımı.
Index("ix_tbl_usage_daily_workspace", usage_daily.c.workspace_id, usage_daily.c.usage_date)

# Her gün her sağlayıcı anahtarının harcaması. Satırda çalışma alanı yoktur, bu yüzden hesap
# silinince değişmez.
usage_daily_keys = Table(
    "tbl_usage_daily_keys",
    metadata,
    Column("usage_date", Date, primary_key=True),
    Column("key_id", UUID(as_uuid=True), primary_key=True),
    Column("total_cost", BigInteger, nullable=False),
    _now("updated_at"),
    CheckConstraint("total_cost >= 0", name="not_negative"),
)

# İşlenmiş olayların kimlikleri. Tanımı libs/platform'da, bütün servislerde aynı.
processed_events = processed_events_table(metadata)

# Silinmiş hesapların çalışma alanları. Tanımı libs/platform'da.
deleted_accounts = deleted_accounts_table(metadata)
