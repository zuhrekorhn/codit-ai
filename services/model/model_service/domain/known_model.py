"""Sağlayıcıların modelleri: adları, fiyatları ve sınırları. Katalogda olmayanlar da var."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from model_service.domain.managed_model import PriceAmounts, Provider
from model_service.domain.selection import ReasoningEffort

KnownKind = Literal["text", "image"]


class PriceSourceUnreachableError(Exception):
    """İkinci fiyat kaynağı cevap vermedi. Fiyatın doğru ya da yanlış olduğu anlaşılamadı."""


@dataclass(frozen=True)
class KnownModel:
    provider: Provider
    # Kataloğa yazılacak ad, sağlayıcının önekiyle.
    gateway_model_name: str
    # Fiyat listesinde olmayan modelin türü bilinmez.
    kind: KnownKind | None
    # Sağlayıcının anahtarı bu modeli açıyor.
    is_available: bool
    # Platform bu türde bir modeli bugün çalıştırabiliyor.
    is_supported: bool
    # Katalogdaki yetenek adlarından bu modelde olanlar.
    capabilities: tuple[str, ...]
    # Modelin kabul ettiği düşünme ayarları. Model listede yoksa hepsi.
    reasoning_efforts: tuple[ReasoningEffort, ...]
    max_input_tokens: int | None
    max_output_tokens: int | None
    # Fiyat bilinmiyorsa ya da bizim fiyat alanlarımıza sığmıyorsa None.
    price: PriceAmounts | None
    # Listedeki bir tutar bizim alanlarımıza çevrilemediyse False. Boş kalan alan o zaman "ücreti
    # yok" demek değildir, fiyat bu listeye bakarak değiştirilemez.
    is_price_complete: bool
    # Bizim tuttuğumuz fiyatlardan biri bu tarihte değişecek.
    price_changes_at: datetime | None
    # Bazı saatlerde daha ucuz. price tam fiyattır.
    has_off_peak_price: bool
    # Sağlayıcının modeli kapattığı ya da kapatacağı gün ve yerine önerdiği model.
    closes_at: date | None
    successor: str | None


@dataclass(frozen=True)
class KnownModels:
    models: tuple[KnownModel, ...]
    # Fiyat listesinin geçide yüklendiği zaman.
    prices_loaded_at: datetime | None
    # Liste internetten geldi. False ise LiteLLM kendi içindeki eski kopyayı kullanıyor.
    is_remote: bool


@dataclass(frozen=True)
class ListedModel:
    """Bilinen model ve katalogda zaten varsa oradaki kimliği."""

    known: KnownModel
    catalog_model_id: uuid.UUID | None


def bare_name(gateway_model_name: str) -> str:
    """Adın öneksiz hali. Aynı model katalogda önekli de öneksiz de yazılabilir."""
    return gateway_model_name.rsplit("/", 1)[-1]
