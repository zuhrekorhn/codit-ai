"""Denetim ayarlarının başlangıç değerleri iki yerde duruyor, ikisi aynı mı?

Migration canlıda satırları yazıyor, `seed` ise tabloları migration'sız açan testlerde ve
yerel kurulumda yazıyor. Eski bir migration sonradan değişen kodu okumamalı, bu yüzden
değerlerin kopyasını kendi içinde taşıyor. İkisi sessizce ayrılırsa canlıdaki eşikler
testlerde denediğimden başka olurdu, bu test onu yakalar.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from model_service.domain.moderation_topic import (
    COPIED_FROM_TEXT,
    MEASURED_AT,
    MEASURED_LEVELS,
    MEASURED_WITH,
    UNSUPPORTED,
)

MIGRATION = (
    Path(__file__).parents[1]
    / "migrations"
    / "versions"
    / "2026_12_27_1700-b2d19e4c7a38_denetim_ayarlarini_ekle.py"
)


@pytest.fixture(scope="module")
def migration() -> ModuleType:
    """Migration dosyası rakamla başladığı için adıyla import edilemiyor, dosyadan okuyorum."""
    spec = importlib.util.spec_from_file_location("denetim_migration", MIGRATION)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_esikler_ayni(migration: ModuleType) -> None:
    assert migration.MEASURED == MEASURED_LEVELS


def test_olcumun_kaynagi_ayni(migration: ModuleType) -> None:
    assert migration.MEASURED_WITH == MEASURED_WITH
    assert migration.COPIED == COPIED_FROM_TEXT
    assert MEASURED_AT.isoformat() == migration.MEASURED_AT


def test_saglayicinin_bakmadigi_konular_ayni(migration: ModuleType) -> None:
    assert set(migration.UNSUPPORTED) == set(UNSUPPORTED)
