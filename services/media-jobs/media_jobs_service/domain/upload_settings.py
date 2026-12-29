"""Görsel yüklemeye konan, yöneticinin değiştirebildiği sınır."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class UploadSettings:
    # Bir çalışma alanının bir saatte yükleyebileceği görsel.
    images_per_hour: int


@dataclass(frozen=True)
class SettingsEditor:
    """Ayarı değiştiren yönetici. Denetim kaydına yazılır."""

    user_id: uuid.UUID
    roles: frozenset[str]
