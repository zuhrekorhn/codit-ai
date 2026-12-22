"""Olay şemalarını örnek olaylarla dener.

contracts/events/examples/ altındaki her örnek kendi şemasına uymalı. Aşağıdaki
INVALID_CASES listesindeki her bozuk olay da şemaya takılmalı. Bozuk olaylar geçerli
bir örnekten tek bir alan değiştirilerek üretiliyor, böylece her biri tek bir nedenle
geçersiz oluyor.
"""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

EVENTS_DIR = Path(__file__).resolve().parents[2] / "contracts" / "events"
EXAMPLES_DIR = EVENTS_DIR / "examples"
ENVELOPE_FILE = "envelope.schema.json"

Event = dict[str, Any]


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def schema_files() -> list[Path]:
    return sorted(p for p in EVENTS_DIR.glob("*.v*.json"))


def build_registry() -> Registry:
    """Şemaların birbirine verdiği referansları ($ref) çözebilmek için hepsini kaydeder."""
    resources = [
        (path.name, Resource.from_contents(load_json(path)))
        for path in [EVENTS_DIR / ENVELOPE_FILE, *schema_files()]
    ]
    return Registry().with_resources(resources)


REGISTRY = build_registry()


def validator_for(schema_name: str) -> Draft202012Validator:
    schema = load_json(EVENTS_DIR / schema_name)
    # format_checker olmadan "uuid" ve "date-time" yalnızca açıklama sayılır, denetlenmez.
    return Draft202012Validator(
        schema,
        registry=REGISTRY,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def example_files() -> list[Path]:
    return sorted(EXAMPLES_DIR.glob("*/*.json"))


def schema_name_of(example: Path) -> str:
    # examples/message.completed.v1/valid-trial.json -> message.completed.v1.json
    return f"{example.parent.name}.json"


def errors_of(schema_name: str, event: Event) -> list[str]:
    return [e.message for e in validator_for(schema_name).iter_errors(event)]


@pytest.mark.parametrize("example", example_files(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_example_matches_its_schema(example: Path) -> None:
    assert errors_of(schema_name_of(example), load_json(example)) == []


@pytest.mark.parametrize("schema", schema_files(), ids=lambda p: p.name)
def test_every_schema_has_an_example(schema: Path) -> None:
    folder = EXAMPLES_DIR / schema.name.removesuffix(".json")
    assert list(folder.glob("*.json")), f"{schema.name} için örnek yok: {folder}"


def test_every_example_folder_has_a_schema() -> None:
    for folder in EXAMPLES_DIR.iterdir():
        assert (EVENTS_DIR / f"{folder.name}.json").is_file(), f"Şeması olmayan örnek: {folder}"


@pytest.mark.parametrize("example", example_files(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_example_has_no_undefined_fields(example: Path) -> None:
    """Şemalar tanımadıkları alana izin veriyor (dinleyen hoşgörülü). Yayınlayan ise sıkı
    olmalı: örnekte şemada yazmayan bir alan varsa bu büyük ihtimalle bir yazım hatasıdır."""
    event = load_json(example)
    envelope_fields = set(load_json(EVENTS_DIR / ENVELOPE_FILE)["properties"])
    payload_fields = set(
        load_json(EVENTS_DIR / schema_name_of(example))["properties"]["payload"]["properties"]
    )
    assert set(event) - envelope_fields == set()
    assert set(event["payload"]) - payload_fields == set()


def example(name: str) -> Event:
    event: Event = load_json(EXAMPLES_DIR / name)
    return event


def changed(name: str, change: Callable[[Event], None]) -> tuple[str, Event]:
    """Örneğin bir kopyasını alır, değişikliği uygular ve şema adıyla birlikte döner."""
    event = copy.deepcopy(example(name))
    change(event)
    return schema_name_of(EXAMPLES_DIR / name), event


def set_payload(field: str, value: Any) -> Callable[[Event], None]:
    def change(event: Event) -> None:
        event["payload"][field] = value

    return change


def drop_payload(field: str) -> Callable[[Event], None]:
    def change(event: Event) -> None:
        del event["payload"][field]

    return change


def set_envelope(field: str, value: Any) -> Callable[[Event], None]:
    def change(event: Event) -> None:
        event[field] = value

    return change


MEMBER = "message.completed.v1/valid-member-auto.json"
MANUAL = "message.completed.v1/valid-member-manual-cancelled.json"
TRIAL = "message.completed.v1/valid-trial.json"
SEARCHED = "message.completed.v1/valid-member-web-search.json"
TRIED = "model.tried.v1/valid-answered.json"
IMAGE = "media.completed.v1/valid-image.json"
MEDIA_FAILED = "media.failed.v1/valid.json"
NOT_STARTED = "media.failed.v1/valid-not-started.json"

INVALID_CASES = {
    "üye mesajında rezerv boş olamaz": changed(MEMBER, set_payload("reservation_id", None)),
    "hata veren üye mesajında rezerv boş olamaz": changed(
        "message.failed.v1/valid-member-after-fallback.json", set_payload("reservation_id", None)
    ),
    "üye mesajında çalışma alanı boş olamaz": changed(MEMBER, set_payload("workspace_id", None)),
    "deneme mesajında rezerv olamaz": changed(
        TRIAL, set_payload("reservation_id", "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c99")
    ),
    "deneme mesajında çalışma alanı olamaz": changed(
        TRIAL, set_payload("workspace_id", "8a2b3c4d-5e6f-4a1b-9c2d-3e4f5a6b7c81")
    ),
    "elle seçimde istenen model boş olamaz": changed(
        MANUAL, set_payload("requested_model_id", None)
    ),
    "platform gideri eksi olamaz": changed(MANUAL, set_payload("platform_cost", -1)),
    "tanımsız maliyet notu olamaz": changed(MANUAL, set_payload("cost_notes", ["yok"])),
    "otomatik seçimde istenen model olamaz": changed(
        MEMBER, set_payload("requested_model_id", "f4a5b6c7-d8e9-4f0a-9b2c-3d4e5f6a7b01")
    ),
    "maliyet eksi olamaz": changed(MEMBER, set_payload("cost", -1)),
    "maliyet küsuratlı olamaz": changed(MEMBER, set_payload("cost", 0.5)),
    "bilinmeyen bitiş nedeni": changed(MEMBER, set_payload("finish_reason", "timeout")),
    "zorunlu alan eksik": changed(MEMBER, drop_payload("finish_reason")),
    "arama yapıldıysa fiyatı boş olamaz": changed(
        SEARCHED, set_payload("web_search_per_call", None)
    ),
    "arama yapılmadıysa ücreti olamaz": changed(SEARCHED, set_payload("web_search_calls", 0)),
    "aramanın alanları yarım olamaz": changed(SEARCHED, drop_payload("web_search_calls")),
    "event_id uuid değil": changed(MEMBER, set_envelope("event_id", "123")),
    "occurred_at tarih değil": changed(MEMBER, set_envelope("occurred_at", "dün akşam")),
    "trace_id biçimi yanlış": changed(MEMBER, set_envelope("trace_id", "ABC")),
    "olay adı şemayla uyuşmuyor": changed(
        "user.deleted.v1/valid.json", set_envelope("event_type", "user.removed")
    ),
    "yanlış yayınlayan": changed(
        "message.failed.v1/valid-member-after-fallback.json", set_envelope("producer", "billing")
    ),
    "cevap veren denemenin bitiş nedeni boş olamaz": changed(
        TRIED, set_payload("finish_reason", None)
    ),
    "hata veren denemenin bitiş nedeni olamaz": changed(
        TRIED, set_payload("error_code", "timeout")
    ),
    "denemenin token sayıları yarım olamaz": changed(TRIED, set_payload("output_tokens", None)),
    "denemenin notları eksik olamaz": changed(TRIED, drop_payload("cost_notes")),
    "bilinmeyen medya türü": changed(IMAGE, set_payload("kind", "audio")),
    "token fiyatında birim fiyatı olamaz": changed(IMAGE, set_payload("unit_price", 4000000)),
    "token fiyatında token sayısı boş olamaz": changed(IMAGE, set_payload("output_tokens", None)),
    "bilinmeyen görsel kalitesi": changed(
        IMAGE, set_payload("options", {"aspect": "square", "quality": "auto"})
    ),
    "tamamlanan görselin dosyası olmalı": changed(IMAGE, set_payload("file_ids", [])),
    "bilinmeyen görsel hata kodu": changed(MEDIA_FAILED, set_payload("error_code", "oops")),
    "başlamayan işin tutarı olamaz": changed(NOT_STARTED, set_payload("platform_cost", 1)),
    "başlamayan işin token'ı olamaz": changed(NOT_STARTED, set_payload("input_tokens", 0)),
    "payload eksik": changed(
        "user.registered.v1/valid-without-trial.json", lambda event: event.pop("payload")
    ),
}


@pytest.mark.parametrize(("schema_name", "event"), INVALID_CASES.values(), ids=list(INVALID_CASES))
def test_invalid_event_is_rejected(schema_name: str, event: Event) -> None:
    assert errors_of(schema_name, event) != []
