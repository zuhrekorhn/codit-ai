"""Katalogdaki modeli değiştirme, açma ve kapama kuralları (contracts/openapi/model.yaml)."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from typing import TypedDict

from model_service.domain.image_options import (
    ASPECTS,
    QUALITIES,
    REQUIRED_ASPECTS,
    ImageOption,
    OptionKey,
)
from model_service.domain.managed_model import (
    InvalidFieldError,
    KindMismatchError,
    ManagedModel,
    search_fits,
)
from model_service.domain.selection import ReasoningEffort


class FieldLockedError(Exception):
    """Alan hiç değişmez ya da modelin bu durumunda değiştirilemez."""


class ModelInUseError(Exception):
    """Model yönlendirme kurallarında kullanılıyor, önce orada yerine başkası seçilmeli."""

    def __init__(self, task_types: tuple[str, ...]) -> None:
        super().__init__(", ".join(task_types))
        self.task_types = task_types


class ImageOptionsIncompleteError(Exception):
    """Görsel modelinin boyut tablosu eksik ya da açık model için ölçülmemiş satır var."""

    def __init__(self, rows: tuple[OptionKey, ...]) -> None:
        super().__init__(", ".join(f"{aspect}/{quality}" for aspect, quality in rows))
        self.rows = rows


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
    if "capabilities" in changes and not search_fits(
        result.kind, result.provider, result.capabilities, result.current_price.amounts
    ):
        raise InvalidFieldError("capabilities")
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


def with_image_options(model: ManagedModel, rows: Sequence[ImageOption]) -> ManagedModel:
    """Görsel modelinin boyut tablosunu baştan yazar. Kısmi değişiklik yoktur."""
    if model.kind != "image":
        raise KindMismatchError
    keys = [(row.aspect, row.quality) for row in rows]
    if len(set(keys)) != len(keys):
        raise InvalidFieldError("image_options")
    ordered = tuple(sorted(rows, key=_order))
    _check_image_options(model, ordered, active=model.status == "active")
    return replace(model, image_options=ordered)


def _order(row: ImageOption) -> tuple[int, int]:
    return ASPECTS.index(row.aspect), QUALITIES.index(row.quality)


def _check_image_options(model: ManagedModel, rows: Sequence[ImageOption], *, active: bool) -> None:
    """Hem tablo yazılırken hem model açılırken çalışır, ikisi de modelin satırını kilitler.

    Zorunlu oranların her kalitesi tabloda vardır. Geniş ve uzun oran eksik olabilir.
    LiteLLM'deki (token fiyatlı) modelde her satırın token sayısı vardır, açık modelde her satır
    ölçülmüştür. fal'daki (görsel başına fiyatlı) modelde token sayısı yoktur ve satır ölçülmüş
    sayılmaz.
    """
    present = {(row.aspect, row.quality) for row in rows}
    missing = tuple((a, q) for a in REQUIRED_ASPECTS for q in QUALITIES if (a, q) not in present)
    if missing:
        raise ImageOptionsIncompleteError(missing)
    if model.gateway == "fal":
        if any(row.expected_output_tokens is not None or row.measured for row in rows):
            raise KindMismatchError
        return
    unusable = tuple(
        (row.aspect, row.quality)
        for row in rows
        if row.expected_output_tokens is None or (active and not row.measured)
    )
    if unusable:
        raise ImageOptionsIncompleteError(unusable)


def activated(model: ManagedModel, now: datetime) -> ManagedModel:
    """activated_at ilk açılışın zamanıdır, sonra değişmez. Zaten aktif model aynen döner.

    Görsel modeli boyut tablosu tam ve her satırı ölçülmüş olmadan açılamaz.
    """
    if model.kind == "image" and model.status != "active":
        _check_image_options(model, model.image_options, active=True)
    return replace(
        model,
        status="active",
        activated_at=model.activated_at or now,
        deactivated_at=None,
        closed_with_provider=False,
    )


def deactivated(model: ManagedModel, now: datetime) -> ManagedModel:
    """Zaten pasifse pasif kalır, ama artık sağlayıcısıyla birlikte açılmaz."""
    if model.status == "inactive":
        return replace(model, closed_with_provider=False)
    if model.used_in_rules:
        raise ModelInUseError(model.used_in_rules)
    return replace(model, status="inactive", deactivated_at=now)
