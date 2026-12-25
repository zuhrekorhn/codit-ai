"""Sohbet, sohbete eklenen sıra ve tekrarlanan istek."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from chat_service.domain.content import Content
from chat_service.domain.history import AttachedImage, Turn
from chat_service.domain.image import ImageOptions
from chat_service.domain.owner import Owner


@dataclass(frozen=True)
class ModelPreference:
    """Kullanıcının sohbetteki tercihi. model_id yalnızca manual seçimde doludur."""

    mode: Literal["auto", "manual"]
    model_id: uuid.UUID | None
    # Model gerekirse internette arayabilir. Kullanıcı sohbette kapatabilir (ADR 0017).
    web_search: bool = True


@dataclass(frozen=True)
class Selection:
    """model servisinin tahminde yaptığı seçim. Cevap isteğinde değiştirilmeden geri gönderilir."""

    mode: Literal["auto", "manual", "trial"]
    requested_model_id: uuid.UUID | None
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str
    # Cevap internette arayabilir mi? Kararı model verir.
    web_search: bool = False


@dataclass(frozen=True)
class RequestKey:
    """İstemcinin Idempotency-Key'i ve isteğin hash'i."""

    key: uuid.UUID
    request_hash: str


@dataclass(frozen=True)
class RecordedRequest:
    """Daha önce kaydedilmiş istek ve onun ürettiği cevabın kimliği."""

    request_hash: str
    answer_id: uuid.UUID


@dataclass(frozen=True)
class NewConversation:
    id: uuid.UUID
    owner: Owner
    title: str
    preference: ModelPreference


@dataclass(frozen=True)
class NewTurn:
    """Kaydedilecek sıra: kullanıcı mesajı ve henüz üretilmemiş cevabı."""

    seq: int
    question_id: uuid.UUID
    question: Content
    answer_id: uuid.UUID
    selection: Selection
    # billing'in ayırdığı kredi. Misafirde boştur.
    reservation_id: uuid.UUID | None = None
    # Görsel sırasında dolu. Görselin kredisini media-jobs ayırır, reservation_id boş kalır.
    image: ImageOptions | None = None
    media_job_id: uuid.UUID | None = None
    # Yazıyla istenen görselin tarifi (ADR 0018). Cevabın içeriği olarak saklanır.
    drawing: str | None = None
    # Kullanıcının soruya eklediği görseller.
    attached: tuple[AttachedImage, ...] = ()
    # Görsel yeniden çizilmediyse, dosyaları gösterilecek önceki cevap. Yeni cevap bitmiş yazılır.
    files_of: uuid.UUID | None = None


@dataclass(frozen=True)
class NewVersion:
    """Var olan bir sıranın yeniden üretilecek cevabı."""

    seq: int
    variant: int
    answer_id: uuid.UUID
    selection: Selection
    reservation_id: uuid.UUID | None = None
    image: ImageOptions | None = None
    media_job_id: uuid.UUID | None = None
    drawing: str | None = None


@dataclass(frozen=True)
class ConversationState:
    """Yeni cevap yazılmadan önce sohbetin o anki hali. Sıralar eskiden yeniyedir."""

    preference: ModelPreference
    turns: tuple[Turn, ...]
    next_seq: int
    # Son sıranın en yeni sürümü. Geçmişin hâlâ güncel olduğu bununla anlaşılır.
    latest_answer_id: uuid.UUID
    # Hâlâ üretilen cevap varsa kimliği.
    open_answer_id: uuid.UUID | None


@dataclass(frozen=True)
class ListPosition:
    """Sohbetin listedeki yeri. Liste en son konuşulandan başlar."""

    updated_at: datetime
    id: uuid.UUID


@dataclass(frozen=True)
class Conversation:
    """Kayıtlı sohbetin kullanıcıya gösterilen bilgileri."""

    id: uuid.UUID
    title: str
    preference: ModelPreference
    created_at: datetime
    # Son mesajın ya da yeniden üretmenin zamanı.
    updated_at: datetime

    @property
    def position(self) -> ListPosition:
        return ListPosition(self.updated_at, self.id)


@dataclass(frozen=True)
class ConversationChange:
    """Kullanıcının sohbette değiştirdikleri. None olan alan olduğu gibi kalır."""

    title: str | None = None
    mode: Literal["auto", "manual"] | None = None
    model_id: uuid.UUID | None = None
    # İstekte model_id None olarak geldi, yani kullanıcı model seçimini kaldırdı.
    clears_model: bool = False
    web_search: bool | None = None

    def preference(self, current: ModelPreference) -> ModelPreference:
        """Değişiklikten sonraki tercih. Seçimle model uyuşmazsa ModelRequiredError verir."""
        mode = self.mode or current.mode
        web_search = current.web_search if self.web_search is None else self.web_search
        if mode == "auto":
            if self.model_id is not None:
                raise ModelRequiredError
            return ModelPreference("auto", None, web_search)
        model_id = self.model_id if self.model_id or self.clears_model else current.model_id
        if model_id is None:
            raise ModelRequiredError
        return ModelPreference("manual", model_id, web_search)


class ModelRequiredError(Exception):
    """Elle seçimde model yok ya da otomatik seçimde model verilmiş."""


class ConversationNotFoundError(Exception):
    """Sohbet yok, silinmiş ya da başka bir çalışma alanının."""


class RequestAlreadyRecordedError(Exception):
    """Aynı anahtarla gelen başka bir istek önce davrandı."""

    def __init__(self, recorded: RecordedRequest) -> None:
        super().__init__()
        self.recorded = recorded


class AnswerInProgressError(Exception):
    """Sohbette başka bir cevap üretiliyor ya da geçmiş okunduktan sonra yeni bir cevap eklendi."""

    def __init__(self, answer_id: uuid.UUID) -> None:
        super().__init__()
        self.answer_id = answer_id


class CannotRegenerateError(Exception):
    """İstenen mesaj son sıranın cevabı değil."""

    def __init__(self, message_id: uuid.UUID) -> None:
        super().__init__()
        self.message_id = message_id
