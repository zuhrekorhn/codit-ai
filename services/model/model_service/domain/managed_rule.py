"""Admin'in yönettiği yönlendirme kuralı (services/model/SCHEMA.md, tbl_routing_rules)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from model_service.domain.managed_model import InvalidFieldError, KindMismatchError
from model_service.domain.selection import ModelKind, ModelStatus

# Kuralı olmayan görev türleri default'a, misafir mesajları trial'a düşer.
REQUIRED_RULES = frozenset({"default", "trial"})
# Görsel isteklerinin kuralı. media-jobs model seçilmediğinde buna bakar.
IMAGE_RULE = "image"
# Mesajın görsel isteyip istemediğine bakan modelin kuralı (ADR 0018). Kural yoksa bakılmaz.
ROUTER_RULE = "router"
# Uzun sohbetin eski bölümünü özetleyen modelin kuralı (ADR 0020). Kural yoksa özet çıkmaz.
SUMMARY_RULE = "conversation_summary"


class RuleNotFoundError(Exception):
    """Bu görev türünün kuralı yok."""


class RuleRequiredError(Exception):
    """default ve trial kuralları silinemez, yalnızca değiştirilebilir."""


class ModelNotActiveError(Exception):
    """Kurala yazılmak istenen model yok ya da aktif değil."""


@dataclass(frozen=True)
class RuleModels:
    """Kuralın gösterdiği modeller. Ana model ile yedek farklıdır."""

    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None

    def ids(self) -> list[uuid.UUID]:
        primary, fallback = self.primary_model_id, self.fallback_model_id
        return [primary] if fallback is None else [primary, fallback]


@dataclass(frozen=True)
class ManagedRule:
    task_type: str
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    updated_by: uuid.UUID
    updated_at: datetime


def check_deletable(task_type: str) -> None:
    if task_type in REQUIRED_RULES:
        raise RuleRequiredError


def check_models(
    task_type: str, wanted: RuleModels, found: Sequence[tuple[ModelStatus, ModelKind]]
) -> None:
    """Kurala yazılacak modellerin katalogdaki halleri (found) kurala uyuyor mu?"""
    if len(found) < len(wanted.ids()) or any(status != "active" for status, _ in found):
        raise ModelNotActiveError
    kinds = {kind for _, kind in found}
    if task_type != IMAGE_RULE:
        # Sohbet mesajları bu kurallara düşer, görsel modeli onlara cevap veremez.
        if kinds != {"text"}:
            raise KindMismatchError
        # Yönlendirici cevap vermezse mesaj normal cevaplanır, özet çıkmazsa sohbet özetsiz sürer.
        if task_type in (ROUTER_RULE, SUMMARY_RULE) and wanted.fallback_model_id is not None:
            raise InvalidFieldError("fallback_model_id")
        return
    # Görselde yedek yok: sağlayıcının hatası da ücretlendirilmiş olabilir, yedekle yeniden
    # denemek kullanıcıya bir görsel için iki görselin parasını ödetebilirdi.
    if wanted.fallback_model_id is not None:
        raise InvalidFieldError("fallback_model_id")
    if kinds != {"image"}:
        raise KindMismatchError
