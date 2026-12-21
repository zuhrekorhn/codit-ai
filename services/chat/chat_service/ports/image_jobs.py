"""media-jobs'ta görsel işi açma, başlatma ve iptal (createJob, startJob, cancelJob).

Sıra ADR 0011'in "Görsel cevabı" bölümünde. Gerçek hali adapters/media_jobs_images.py'de.
Kredi retleri ports/credits.py'deki hatalarla döner, kullanıcıya metin cevabındaki gibi gösterilir.
media-jobs cevap vermezse MediaJobsUnavailableError (ports/media_conversations.py) gelir.
"""

import uuid
from dataclasses import dataclass
from typing import Literal, Protocol

from chat_service.domain.image import ImageOptions
from chat_service.ports.media_jobs import JobStatus


class ImageModelNotAvailableError(Exception):
    """Model yok, aktif değil ya da görsel modeli değil (422 model_not_available)."""


class ImageJobRefusedError(Exception):
    """İş açılamaz. code job_conflict ya da job_cancelled'dır.

    job_conflict aynı cevap kimliği başka bir istekle geldi demektir. job_cancelled o kimlik için
    önceden iptal izi bırakıldığını gösterir.
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ImageJobRequest:
    message_id: uuid.UUID
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    # None ise varsayılan görsel modeli.
    model_id: uuid.UUID | None
    options: ImageOptions
    # Gönderilecek metnin UTF-8 bayt sayısı. Rezerv buna göre açılır.
    prompt_bytes: int


@dataclass(frozen=True)
class OpenedImageJob:
    job_id: uuid.UUID
    # Gerçekte kullanılan model. Mesaja bu yazılır.
    model_id: uuid.UUID
    # Tekrarlanan istekte iş kapanmış olabilir.
    status: JobStatus
    error_code: str | None


# started: görsel üretiliyor ya da zaten üretiliyordu. closed: iş bitti ya da hiç başlamadan
# kapandı, sonuç olayla gelir. missing: iş yok ya da iptal edilmiş.
StartOutcome = Literal["started", "closed", "missing"]
# started: iş başlamıştı, iptal edilemez. Sonuç olayla gelir.
CancelOutcome = Literal["cancelled", "started"]


class ImageJobs(Protocol):
    async def create(self, request: ImageJobRequest) -> OpenedImageJob:
        """Krediden yer ayırır ve işi açar. Aynı istekle tekrarlamak güvenlidir."""
        ...

    async def start(self, message_id: uuid.UUID, prompt: str) -> StartOutcome:
        """Metni gönderir, görseli başlatır. Metin media-jobs'ta saklanmaz."""
        ...

    async def cancel(self, message_id: uuid.UUID) -> CancelOutcome:
        """Başlamamış işi kapatır. İş hiç açılmadıysa iptal izi bırakır."""
        ...
