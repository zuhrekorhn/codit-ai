"""Biten tek bir isteğin kullanım kaydı (services/usage/SCHEMA.md, tbl_usage_records)."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

Source = Literal["chat", "media", "admin"]
Status = Literal["completed", "failed"]
SelectionMode = Literal["auto", "manual", "trial"]
FinishReason = Literal["stop", "length", "cancelled", "content_filter"]
Unit = Literal["image", "video_second"]
# Yöneticinin isteği tek deneme (try) ya da soru setinin bir sorusu (eval) olabilir.
# route yöneticinin değildir: model servisi, kullanıcının mesajı görsel istiyor mu diye küçük bir
# modele sormuştur. summary de böyledir: uzun sohbetin eski bölümü özetlenmiştir (ADR 0020).
# script, geliştiricinin bilgisayarındaki ölçüm betiğinin isteğidir.
Purpose = Literal["try", "eval", "route", "summary", "script"]

# Günlük özetin günü bu saate göre değişir.
USAGE_TIMEZONE = ZoneInfo("Europe/Istanbul")
# Yönetici denemelerinin workspace_id'si. Boş bırakılsaydı özette misafirlerin satırına
# karışırdı. account bu kimliği hiç üretmez.
ADMIN_WORKSPACE_ID = uuid.UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")


# Token fiyatları bir milyon token içindir.
PER_MTOK = 1_000_000


@dataclass(frozen=True, kw_only=True)
class CacheUse:
    """Bir cevabın girişinin ne kadarı önbellekten geldi ve bu ne kazandırdı?

    saving, önbellek hiç olmasaydı ödenecek tutarla fark, USD mikro-cent. Önbelleğe yazmak normal
    girişten pahalıdır. Yazılan metin sonra okunmazsa saving eksi olur.
    """

    input_tokens: int = 0
    read_tokens: int = 0
    write_tokens: int = 0
    saving: int = 0


NO_CACHE_USE = CacheUse()


@dataclass(frozen=True)
class KeyCost:
    """Bir sağlayıcı anahtarına düşen tutar, USD mikro-cent. Anahtarın kendisi bilinmez."""

    key_id: uuid.UUID
    cost: int


@dataclass(frozen=True, kw_only=True)
class UsageRecord:
    """Sayılar ve fiyatlar olaydan olduğu gibi gelir, usage token'dan maliyet hesaplamaz.

    Tutarlar USD mikro-cent. Token sayısı ve fiyatı None ise sayı bilinmiyordur. Ücretsiz
    denemede workspace_id ve user_id None olur. Yöneticinin denemesinde (source admin)
    workspace_id ADMIN_WORKSPACE_ID'dir, user_id None'dır.
    """

    source: Source
    # Yalnızca source admin iken doludur.
    purpose: Purpose | None = None
    # Ölçümün adı. Yalnızca purpose script iken doludur.
    run_name: str | None = None
    ref_id: uuid.UUID
    workspace_id: uuid.UUID | None
    user_id: uuid.UUID | None
    trial_session_id: uuid.UUID | None
    model_id: uuid.UUID | None
    status: Status
    error_code: str | None = None
    input_tokens: int | None
    output_tokens: int | None
    input_per_mtok: int | None
    output_per_mtok: int | None
    # Birim fiyatlı medyada token alanları yerine bunlar dolar.
    unit: Unit | None = None
    unit_count: int | None = None
    unit_price: int | None = None
    cost: int
    # cost'un içindedirler (domain/cost.py).
    platform_cost: int
    estimated_cost: int
    cost_notes: tuple[str, ...]
    # cost'un anahtarlara bölünmüş hali. Boşsa isteğin hangi anahtarla gittiği bilinmiyordur.
    key_costs: tuple[KeyCost, ...] = ()
    # Ücreti alınan web aramaları. Ücretleri cost'un içindedir, fiyat aramasız kayıtta None'dır.
    web_search_calls: int = 0
    web_search_cost: int = 0
    web_search_per_call: int | None = None
    latency_ms: int | None = None
    cached_input_tokens: int | None = None
    cache_write_tokens: int | None = None
    cache_read_per_mtok: int | None = None
    cache_write_per_mtok: int | None = None
    selection_mode: SelectionMode | None
    requested_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str | None
    system_prompt_version: str | None = None
    reasoning_effort: str | None = None
    # output_tokens'ın içindedir. None ise bilinmiyor, 0 ise model düşünmedi.
    reasoning_tokens: int | None = None
    fallback_from_model_id: uuid.UUID | None
    # platform_cost'un içindedir: yedeğe geçmeden önceki modelin tutarı.
    fallback_from_cost: int = 0
    finish_reason: FinishReason | None = None
    usage_estimated: bool
    occurred_at: datetime

    @property
    def cache(self) -> CacheUse:
        """Sağlayıcının önbellek sayısını bildirmediği kayıtta hepsi 0 olur.

        Yarıda kesilen cevabın sayıları tahmindir, önbelleği hep 0 yazar. O da sayılmaz, yoksa
        oran olduğundan düşük görünürdü.
        """
        if self.cached_input_tokens is None or self.usage_estimated:
            return NO_CACHE_USE
        read, written = self.cached_input_tokens, self.cache_write_tokens or 0
        price = self.input_per_mtok or 0
        # Önbellek fiyatı yoksa o token'lar giriş fiyatıyla ödenmiştir, kazanç çıkmaz.
        read_price = price if self.cache_read_per_mtok is None else self.cache_read_per_mtok
        write_price = price if self.cache_write_per_mtok is None else self.cache_write_per_mtok
        return CacheUse(
            input_tokens=self.input_tokens or 0,
            read_tokens=read,
            write_tokens=written,
            saving=(read * (price - read_price) - written * (write_price - price)) // PER_MTOK,
        )

    @property
    def usage_date(self) -> date:
        return self.occurred_at.astimezone(USAGE_TIMEZONE).date()
