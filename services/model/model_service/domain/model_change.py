"""Katalogdaki modeli değiştirme, açma ve kapama kuralları (contracts/openapi/model.yaml)."""

from dataclasses import replace
from datetime import datetime
from typing import TypedDict

from model_service.domain.managed_model import ManagedModel
from model_service.domain.selection import ReasoningEffort


class FieldLockedError(Exception):
    """Alan hiç değişmez ya da modelin bu durumunda değiştirilemez."""


class InvalidFieldError(Exception):
    """Yeni değer diğer alanlara uymuyor, ör. modelin türüne ya da kuralın görev türüne."""

    def __init__(self, field: str) -> None:
        super().__init__(field)
        self.field = field


class ModelInUseError(Exception):
    """Model yönlendirme kurallarında kullanılıyor, önce orada yerine başkası seçilmeli."""

    def __init__(self, task_types: tuple[str, ...]) -> None:
        super().__init__(", ".join(task_types))
        self.task_types = task_types


class ModelChanges(TypedDict, total=False):
    """Değişecek alanlar. Sözlükte olmayan alan aynı kalır, None ise alanı boşaltmak demektir."""

    display_name: str
    gateway_model_name: str
    capabilities: tuple[str, ...]
    context_window: int | None
    max_output_tokens: int | None
    reasoning_effort: ReasoningEffort | None


def changed(model: ManagedModel, changes: ModelChanges) -> ManagedModel:
    result = replace(model, **changes)
    # Açılmış bir modelin arkasındaki gerçek model değişirse geçmiş kayıtlar ve fiyat
    # anlamını yitirir. Başka bir model gerekiyorsa kataloğa yenisi eklenir.
    if model.status != "test" and result.gateway_model_name != model.gateway_model_name:
        raise FieldLockedError
    _check_limits(result, changes)
    if result.kind != "text" and result.reasoning_effort is not None:
        raise InvalidFieldError("reasoning_effort")
    return result


def _check_limits(model: ManagedModel, changes: ModelChanges) -> None:
    """Metin modelinde iki sınır da doludur ve cevap pencereden kısadır, diğerlerinde boştur."""
    window, output = model.context_window, model.max_output_tokens
    for field, value in (("context_window", window), ("max_output_tokens", output)):
        if (model.kind == "text") != (value is not None):
            raise InvalidFieldError(field)
    if window is not None and output is not None and output >= window:
        # Hata, admin'in gönderdiği alana yazılır.
        raise InvalidFieldError(
            "max_output_tokens" if "max_output_tokens" in changes else "context_window"
        )


def activated(model: ManagedModel, now: datetime) -> ManagedModel:
    """activated_at ilk açılışın zamanıdır, sonra değişmez. Zaten aktif model aynen döner."""
    return replace(
        model, status="active", activated_at=model.activated_at or now, deactivated_at=None
    )


def deactivated(model: ManagedModel, now: datetime) -> ManagedModel:
    """Zaten pasifse aynen döner."""
    if model.status == "inactive":
        return model
    if model.used_in_rules:
        raise ModelInUseError(model.used_in_rules)
    return replace(model, status="inactive", deactivated_at=now)
