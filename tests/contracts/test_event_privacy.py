"""Hiçbir olay şeması kişisel veri taşıyan bir alan tanımlamaz.

Kural contracts/events/README.md dosyasında. Bu kontrolü olay yazılırken değil burada
yapıyorum. Olay iş verisiyle aynı transaction'da yazılır. Kontrol canlıda tetiklenseydi
kullanıcının işlemi de geri alınırdı. Hata şema yazılırken yakalanmalı.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from codit_platform.log import SENSITIVE_KEYS

EVENTS_DIR = Path(__file__).resolve().parents[2] / "contracts" / "events"


def property_names(schema: Any) -> Iterator[str]:
    """Şemanın her derinliğinde properties altında tanımlı alan adları."""
    if isinstance(schema, dict):
        for name, value in schema.items():
            if name == "properties" and isinstance(value, dict):
                yield from value
            yield from property_names(value)
    elif isinstance(schema, list):
        for item in schema:
            yield from property_names(item)


@pytest.mark.parametrize("path", sorted(EVENTS_DIR.glob("*.json")), ids=lambda p: p.name)
def test_olay_semasinda_kisisel_veri_alani_yoktur(path: Path) -> None:
    schema = json.loads(path.read_text(encoding="utf-8"))

    found = {name for name in property_names(schema) if name.lower() in SENSITIVE_KEYS}

    assert found == set(), f"{path.name} kişisel veri alanı tanımlıyor: {sorted(found)}"


def test_ic_ice_alanlar_da_bulunur() -> None:
    schema: dict[str, Any] = {
        "properties": {"payload": {"properties": {"user": {"properties": {"email": {}}}}}}
    }

    assert "email" in set(property_names(schema))
