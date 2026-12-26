"""message.completed ve message.failed olaylarının kullanım kaydına çevrilmesi."""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from codit_platform.consumer import Event, PermanentEventError

from usage_service.adapters.message_events import to_usage_record

EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "events" / "examples"
AFTER_FALLBACK = "message.completed.v1/valid-member-after-fallback"
MESSAGE_EXAMPLES = [
    pytest.param(path, id=f"{path.parent.name}-{path.stem}")
    for path in sorted(EXAMPLES.glob("message.*/*.json"))
]


def test_basarili_cevabin_sayilari_olaydan_gelir() -> None:
    body = (EXAMPLES / "message.completed.v1" / "valid-member-manual-cancelled.json").read_bytes()

    record = to_usage_record(Event.model_validate_json(body))

    assert record.source == "chat"
    assert record.ref_id == uuid.UUID("c1d2e3f4-a5b6-4c7d-8e9f-0a1b2c3d4e02")
    assert (record.status, record.error_code) == ("completed", None)
    assert (record.input_tokens, record.output_tokens) == (800, 120)
    assert (record.input_per_mtok, record.output_per_mtok) == (250_000_000, 1_000_000_000)
    # 320.000 cevabın, 38.000 yarıda kalan düşünmenin tutarı. İkisi de tahmin.
    assert (record.cost, record.platform_cost, record.estimated_cost) == (358_000, 38_000, 358_000)
    assert record.cost_notes == ("counted_text", "hidden_thinking")
    assert (record.finish_reason, record.usage_estimated) == ("cancelled", True)
    assert record.system_prompt_version == "v1"
    assert record.occurred_at == datetime(2026, 12, 10, 9, 35, tzinfo=UTC)


@pytest.mark.parametrize("field", ["system_prompt_version", "reasoning_effort", "reasoning_tokens"])
def test_alan_eklenmeden_once_yazilmis_olay_da_islenir(
    make_event: Callable[..., bytes], field: str
) -> None:
    event = json.loads(make_event("message.completed.v1/valid-member-auto"))
    del event["payload"][field]

    assert getattr(to_usage_record(Event.model_validate(event)), field) is None


def test_arama_sayisi_ve_ucreti_olaydan_gelir_ve_tutara_eklenmez() -> None:
    body = (EXAMPLES / "message.completed.v1" / "valid-member-web-search.json").read_bytes()

    record = to_usage_record(Event.model_validate_json(body))

    assert (record.web_search_calls, record.web_search_cost) == (2, 2_000_000)
    assert (record.web_search_per_call, record.cost) == (1_000_000, 2_885_000)


def test_arama_alanlari_olmayan_eski_olayda_arama_sifirdir(
    make_event: Callable[..., bytes],
) -> None:
    event = json.loads(make_event("message.completed.v1/valid-member-web-search"))
    for field in ("web_search_calls", "web_search_cost", "web_search_per_call"):
        del event["payload"][field]

    record = to_usage_record(Event.model_validate(event))

    assert (record.web_search_calls, record.web_search_cost) == (0, 0)
    assert record.web_search_per_call is None


def test_hatali_cevapta_yalnizca_dusunme_ayari_bilinir() -> None:
    body = (EXAMPLES / "message.failed.v1" / "valid-member-after-fallback.json").read_bytes()

    record = to_usage_record(Event.model_validate_json(body))

    assert (record.reasoning_effort, record.reasoning_tokens) == ("none", None)
    assert record.latency_ms == 30_400


def test_ilk_modelin_tutari_olaydan_gelir(make_event: Callable[..., bytes]) -> None:
    record = to_usage_record(Event.model_validate_json(make_event(AFTER_FALLBACK)))

    assert (record.fallback_from_cost, record.platform_cost, record.cost) == (
        9_000,
        21_000,
        906_000,
    )


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"platform_cost": 8_999}, id="giderden_cok"),
        pytest.param({"fallback_from_model_id": None}, id="ilk_model_yok"),
    ],
)
def test_ilk_modelin_tutarsiz_tutari_kaydi_dusurmez(
    make_event: Callable[..., bytes], caplog: pytest.LogCaptureFixture, changes: dict[str, Any]
) -> None:
    record = to_usage_record(Event.model_validate_json(make_event(AFTER_FALLBACK, **changes)))

    assert record.fallback_from_cost == 0
    assert record.platform_cost == changes.get("platform_cost", 21_000)
    assert "usage.wrong_fallback_cost" in caplog.text


def test_hatali_cevabin_kodu_olaydan_gelir() -> None:
    body = (EXAMPLES / "message.failed.v1" / "valid-trial-model-unavailable.json").read_bytes()

    record = to_usage_record(Event.model_validate_json(body))

    assert (record.status, record.error_code) == ("failed", "model_unavailable")
    assert record.workspace_id is None
    assert record.trial_session_id == uuid.UUID("b7c8d9e0-f1a2-4b3c-8d4e-5f6a7b8c9d02")
    assert (record.input_tokens, record.cost, record.latency_ms) == (None, 0, None)


@pytest.mark.parametrize(
    ("example", "notes"),
    [
        # Alan hiç yoksa notu usage çıkarır, boş listeye dokunmaz.
        ("message.completed.v1/valid-member-manual-cancelled", None),
        ("message.completed.v1/valid-member-manual-cancelled", []),
        ("message.completed.v1/valid-member-auto", ["yeni_bir_not"]),
    ],
)
def test_not_yalnizca_olayda_hic_yoksa_cikarilir(
    make_event: Callable[..., bytes], example: str, notes: list[str] | None
) -> None:
    event = json.loads(make_event(example))
    event["payload"].pop("cost_notes", None)
    if notes is not None:
        event["payload"]["cost_notes"] = notes

    record = to_usage_record(Event.model_validate(event))

    assert record.cost_notes == (
        ("counted_text", "cost_unknown") if notes is None else tuple(notes)
    )


@pytest.mark.parametrize(
    ("occurred_at", "day"),
    [
        # İstanbul UTC'den 3 saat ileride, gün orada 21:00 UTC'de değişir.
        ("2026-12-10T20:59:59Z", date(2026, 12, 10)),
        ("2026-12-10T21:00:00Z", date(2026, 12, 11)),
    ],
)
def test_gun_istanbul_saatine_gore_belirlenir(
    make_event: Callable[..., bytes], occurred_at: str, day: date
) -> None:
    body = make_event("message.completed.v1/valid-trial", occurred_at=occurred_at)

    assert to_usage_record(Event.model_validate_json(body)).usage_date == day


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"cost": None}, id="maliyet_yok"),
        pytest.param({"cost": 0.5}, id="maliyet_tam_sayi_degil"),
        pytest.param({"selection_mode": "router"}, id="secim_bilinmiyor"),
        pytest.param({"model_id": "sonnet"}, id="kimlik_degil"),
    ],
)
def test_sozlesmeye_uymayan_icerik_hic_islenemez(
    make_event: Callable[..., bytes], changes: dict[str, Any]
) -> None:
    body = make_event("message.completed.v1/valid-member-auto", **changes)

    with pytest.raises(PermanentEventError):
        to_usage_record(Event.model_validate_json(body))


@pytest.mark.parametrize("path", MESSAGE_EXAMPLES)
def test_sozlesmedeki_her_ornek_cevrilir(path: Path) -> None:
    event = json.loads(path.read_text(encoding="utf-8"))

    record = to_usage_record(Event.model_validate(event))

    assert str(record.ref_id) == event["payload"]["message_id"]
