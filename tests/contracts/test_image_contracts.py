"""Görselin ayarları ve metin sınırı birden çok sözleşmede yazıyor, hepsi aynı şeyi söylemeli.

Ayarların değerleri common.yaml'da tanımlı, media.* olayları kendi kopyasını taşır. Metnin
bayt sınırı karakter sınırının 4 katıdır, çünkü bir karakter UTF-8'de en fazla 4 bayttır.
"""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
EVENTS = ["media.completed.v1.json", "media.failed.v1.json"]
BYTES_PER_CHAR = 4


def _openapi(name: str) -> dict[str, Any]:
    result: dict[str, Any] = yaml.safe_load(
        (CONTRACTS / "openapi" / f"{name}.yaml").read_text(encoding="utf-8")
    )
    return result


def _schema(name: str, schema: str) -> dict[str, Any]:
    result: dict[str, Any] = _openapi(name)["components"]["schemas"][schema]
    return result


def _event(file: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads((CONTRACTS / "events" / file).read_text(encoding="utf-8"))
    return result


def _event_options(file: str) -> dict[str, Any]:
    """Olaydaki ayarların şeması. media.failed onu media.completed'den alır."""
    ref = _event(file)["properties"]["payload"]["properties"]["options"]["$ref"]
    target, pointer = ref.split("#")
    assert pointer == "/$defs/options"
    result: dict[str, Any] = _event(target or file)["$defs"]["options"]
    return result


@pytest.mark.parametrize("file", EVENTS)
def test_olaydaki_ayarlar_sozlesmedekiyle_ayni(file: str) -> None:
    options = _event_options(file)
    common = _schema("common", "ImageOptions")

    assert set(options["required"]) == set(common["required"])
    assert options["properties"]["aspect"]["enum"] == _schema("common", "ImageAspect")["enum"]
    assert options["properties"]["quality"]["enum"] == _schema("common", "ImageQuality")["enum"]


def test_bayt_siniri_karakter_sinirinin_dort_kati() -> None:
    characters = _schema("media-jobs", "StartRequest")["properties"]["prompt"]["maxLength"]
    job = _schema("media-jobs", "JobRequest")["properties"]["prompt_bytes"]
    estimate = _schema("model", "MediaCostRequest")["properties"]["prompt_bytes"]

    assert job["maximum"] == estimate["maximum"] == BYTES_PER_CHAR * characters
    assert job["minimum"] == estimate["minimum"] == 1
