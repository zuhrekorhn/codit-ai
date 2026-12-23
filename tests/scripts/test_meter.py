"""scripts/meter.py: ölçümün harcama sınırı ve kayda gönderilmesi."""

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from meter import Meter, request_row
from model_service.record_script_requests import ScriptRequest

ANSWER = {"cost": 70, "input_tokens": 1_000, "output_tokens": 5, "finish_reason": "stop"}


def _row(model: str = "gpt-x", **result: Any) -> dict[str, Any]:
    return request_row(model, "low", ANSWER | result, asked_at=datetime(2026, 12, 22, tzinfo=UTC))


class _Service:
    def __init__(self) -> None:
        self.is_down = False
        self.rows: list[dict[str, Any]] = []

    def __call__(self, rows: Sequence[dict[str, Any]]) -> None:
        if self.is_down:
            raise OSError("kapalı")
        self.rows += rows


def test_yoldaki_istekler_de_sinira_sayilir(tmp_path: Path) -> None:
    meter = Meter("Deneme", 250, folder=tmp_path, send=_Service())

    assert [meter.reserve(100), meter.reserve(100), meter.reserve(100)] == [True, True, False]
    # Ucuz çıkan istek yer açar.
    meter.settle(100, _row(cost=10))
    assert meter.reserve(100)


def test_yarida_kalan_olcumun_harcamasi_da_kayda_gider(tmp_path: Path) -> None:
    service = _Service()

    def measure() -> None:
        with Meter("Deneme", folder=tmp_path, send=service) as meter:
            meter.settle(0, _row())
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        measure()

    (sent,) = service.rows
    # Servisin beklediği biçimdedir ve tutarı servise bırakır.
    request = ScriptRequest.model_validate(sent)
    assert (request.run_name, request.known_cost) == ("Deneme", None)


def test_gonderilemeyen_istek_sonra_bir_kez_gider(tmp_path: Path) -> None:
    service = _Service()
    service.is_down = True
    with Meter("Deneme", folder=tmp_path, send=service) as meter:
        meter.settle(0, _row())
    service.is_down = False

    for _ in range(2):
        with Meter("Deneme", folder=tmp_path, send=service) as meter:
            assert meter.used == 70

    assert len(service.rows) == 1


def test_sahte_modelin_istegi_kayda_gitmez(tmp_path: Path) -> None:
    service = _Service()

    with Meter("Deneme", folder=tmp_path, send=service) as meter:
        meter.settle(0, _row("fake-chat"))

    assert service.rows == []


def test_hatanin_ucretli_olup_olmadigi_kayda_gider() -> None:
    row = request_row("gpt-x", "low", {"error": "unfinished", "charged": True, "cost": 900})

    assert (row["error"], row["may_be_billed"], "usage" in row) == ("provider_error", True, False)
