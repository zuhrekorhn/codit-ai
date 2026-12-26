"""Cevap üretirken model servisine giden ve ondan gelen bilgiler (contracts/openapi/model.yaml)."""

import dataclasses
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Self

from chat_service.domain.content import WebSearch, WebSource
from chat_service.domain.conversation import Selection
from chat_service.domain.history import HistoryMessage

FinishReason = Literal["stop", "length", "cancelled", "content_filter"]
# Kullanıcı aramayı istediği halde neden aranamayacağı: kredi yetmiyor, model desteklemiyor ya da
# arama şu an kapalı.
SearchOff = Literal["credit", "model", "unavailable"]
SearchStatus = Literal["started", "done", "failed"]
ImageType = Literal["image/png", "image/jpeg", "image/webp"]
# contracts/events/README.md, Hata kodları tablosu.
FailureCode = Literal[
    "provider_error", "timeout", "model_unavailable", "connection_lost", "interrupted"
]


class ModelNotAvailableError(Exception):
    """Elle seçilen model kullanılamıyor."""


class ModelCannotSeeImagesError(Exception):
    """Elle seçilen model görsel okuyamıyor, mesajda ise görsel var."""


class ContextTooLongError(Exception):
    """Sohbet modelin bağlam penceresine sığmıyor."""


class CostLimitTooLowError(Exception):
    """Verilen tutar en kısa cevaba da yetmiyor."""


@dataclass(frozen=True)
class Estimate:
    """Cevaptan önce yapılan tahmin. Maliyet en kötü durumdur, USD mikro-cent."""

    cost: int
    max_output_tokens: int
    selection: Selection
    web_search_off: SearchOff | None = None


@dataclass(frozen=True)
class LoadedImage:
    """Modele gidecek görselin baytları. Log'a yazılmasın diye repr'de içerik yok."""

    content_type: ImageType
    content: bytes = field(repr=False)


@dataclass(frozen=True)
class CompletionRequest:
    answer_id: uuid.UUID
    messages: tuple[HistoryMessage, ...]
    selection: Selection
    max_output_tokens: int
    deadline_at: datetime
    # model aynı sohbeti hep aynı sağlayıcı anahtarıyla cevaplar, yoksa önbellek işe yaramaz.
    conversation_id: uuid.UUID
    # messages'tan önceki bölümün özeti (ADR 0020). Tahmindekiyle aynıdır.
    summary: str | None = None
    # Görsellerin okunacağı çalışma alanı. Misafirde None, onun görseli olmaz.
    workspace_id: uuid.UUID | None = None
    # Okunabilen görseller, dosya kimliğine göre. Cevaptan hemen önce dolar.
    images: Mapping[uuid.UUID, LoadedImage] = field(default_factory=dict, repr=False)

    @property
    def has_images(self) -> bool:
        return any(message.attached for message in self.messages)


@dataclass(frozen=True)
class TextChunk:
    """Cevabın yeni gelen metin parçası."""

    text: str


@dataclass(frozen=True)
class SearchProgress:
    """Web aramasının durumu. Aranan metin buraya gelmez."""

    status: SearchStatus


@dataclass(frozen=True)
class KeyCost:
    """Bir sağlayıcı anahtarına düşen tutar. chat onu yalnızca olaya iletir."""

    key_id: uuid.UUID
    cost: int


@dataclass(frozen=True)
class AnswerDone:
    """Cevap tamamlandı ya da durduruldu. Tutarlar USD mikro-cent."""

    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    finish_reason: FinishReason
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    input_per_mtok: int
    output_per_mtok: int
    cache_read_per_mtok: int | None
    cache_write_per_mtok: int | None
    cost: int
    usage_estimated: bool
    latency_ms: int
    system_prompt_version: str
    # Cevabı üreten modelin düşünme ayarı. Değerlerini model servisi belirler.
    reasoning_effort: str | None = None
    # output_tokens'ın düşünmeye giden kısmı, sağlayıcı bildirmediyse None.
    reasoning_tokens: int | None = None
    # Kullanıcıdan alınmayan ek tutar, cost'un içinde değildir.
    platform_cost: int = 0
    # Tutarın neden kesin olmadığı. Boş liste "tutar kesin", None "bilmiyorum" demektir.
    cost_notes: tuple[str, ...] | None = None
    # Ücreti alınan aramalar. Ücretleri cost'un içindedir.
    web_search_calls: int = 0
    web_search_cost: int = 0
    web_search_per_call: int | None = None
    # Tutarın sağlayıcı anahtarlarına bölünmüş hali. Boşsa anahtar bilinmiyordur.
    key_costs: tuple[KeyCost, ...] = ()
    # platform_cost'un yedeğe geçmeden önceki modele ait kısmı.
    fallback_from_cost: int = 0
    sources: tuple[WebSource, ...] = ()

    @property
    def web_search(self) -> WebSearch | None:
        """Bu cevapta arama yapılmadıysa None."""
        return WebSearch(self.sources) if self.web_search_calls or self.sources else None


@dataclass(frozen=True)
class AnswerSpending:
    """Son olayı alınamayan cevabın harcaması. model'in kaydından okunur.

    running: model cevabı henüz bitirmedi ya da ortasında çöktü. Tutar o zaman tahmindir.
    """

    running: bool
    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    input_tokens: int | None
    output_tokens: int | None
    input_per_mtok: int | None
    output_per_mtok: int | None
    cost: int
    platform_cost: int
    cost_notes: tuple[str, ...]
    usage_estimated: bool
    latency_ms: int
    system_prompt_version: str
    reasoning_effort: str | None
    web_search_calls: int = 0
    web_search_cost: int = 0
    web_search_per_call: int | None = None
    key_costs: tuple[KeyCost, ...] = ()
    fallback_from_cost: int = 0


@dataclass(frozen=True)
class AnswerFailed:
    """Cevap hatayla bitti. Kullanım bilinmiyorsa token ve fiyat alanları None, maliyet 0 olur."""

    code: FailureCode
    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    input_tokens: int | None
    output_tokens: int | None
    input_per_mtok: int | None
    output_per_mtok: int | None
    cost: int
    usage_estimated: bool
    # Sonuç model servisinden gelmediyse None.
    system_prompt_version: str | None
    reasoning_effort: str | None = None
    # Kullanıcıdan alınmayan ek tutar, cost'un içinde değildir.
    platform_cost: int = 0
    # Tutarın neden kesin olmadığı. Boş liste "tutar kesin", None "bilmiyorum" demektir.
    cost_notes: tuple[str, ...] | None = None
    # Sonuç model servisinden gelmediyse None.
    latency_ms: int | None = None
    web_search_calls: int = 0
    web_search_cost: int = 0
    web_search_per_call: int | None = None
    key_costs: tuple[KeyCost, ...] = ()
    fallback_from_cost: int = 0

    @classmethod
    def without_usage(cls, model_id: uuid.UUID, code: FailureCode) -> Self:
        """Kullanımı model'den öğrenilemeyen hata. model_id tahmindeki birinci tercihtir."""
        return cls(
            code=code,
            model_id=model_id,
            fallback_from_model_id=None,
            input_tokens=None,
            output_tokens=None,
            input_per_mtok=None,
            output_per_mtok=None,
            cost=0,
            usage_estimated=True,
            system_prompt_version=None,
            cost_notes=("cost_unknown",),
        )

    @classmethod
    def not_charged(cls, model_id: uuid.UUID, code: FailureCode) -> Self:
        """Sağlayıcıya hiç gitmeyen isteğin hatası. Harcama bilinmiyor değil, kesin sıfırdır."""
        unknown = cls.without_usage(model_id, code)
        return dataclasses.replace(unknown, usage_estimated=False, cost_notes=())

    @property
    def spending_unknown(self) -> bool:
        """Hatayı model göndermedi, chat kendisi yazdı ve harcamayı bilmiyor."""
        return self.system_prompt_version is None and self.cost_notes != ()

    def with_spending(self, spending: AnswerSpending) -> Self:
        fields = dataclasses.asdict(spending)
        del fields["running"]
        # asdict içteki kayıtları da sözlüğe çevirir.
        fields["key_costs"] = spending.key_costs
        return dataclasses.replace(self, **fields)


# Akan cevabın parçaları. Sonuncusu her zaman AnswerDone ya da AnswerFailed'dir.
AnswerPart = TextChunk | SearchProgress | AnswerDone | AnswerFailed
