"""Sohbet, sohbete eklenen sıra ve tekrarlanan istek."""

import uuid
from dataclasses import dataclass
from typing import Literal

from chat_service.domain.content import Content


@dataclass(frozen=True)
class ModelPreference:
    """Kullanıcının sohbetteki tercihi. model_id yalnızca manual seçimde doludur."""

    mode: Literal["auto", "manual"]
    model_id: uuid.UUID | None


@dataclass(frozen=True)
class Selection:
    """model servisinin tahminde yaptığı seçim. Cevap isteğinde değiştirilmeden geri gönderilir."""

    mode: Literal["auto", "manual", "trial"]
    requested_model_id: uuid.UUID | None
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str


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
    workspace_id: uuid.UUID
    created_by: uuid.UUID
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


class RequestAlreadyRecordedError(Exception):
    """Aynı anahtarla gelen başka bir istek önce davrandı."""

    def __init__(self, recorded: RecordedRequest) -> None:
        super().__init__()
        self.recorded = recorded
