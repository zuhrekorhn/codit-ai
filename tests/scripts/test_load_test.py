"""Yük denemesi betiğinin ağa çıkmayan parçalarının testleri."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import load_test
import yaml
from load_test import Answer, Balance, credit_summary, events, percentile, summary

ROOT = Path(__file__).parents[2]


def test_yuzdelik_listedeki_bir_degerdir() -> None:
    values = [4.0, 1.0, 3.0, 2.0]

    assert (percentile(values, 50), percentile(values, 95), percentile([], 50)) == (2.0, 4.0, 0.0)


def test_ozet_hata_oranini_ve_nedenlerini_yazar() -> None:
    answers = [Answer("ok", 0.2, 0.5)] * 3 + [Answer("503 service_unavailable")]

    lines = summary(answers, [0.01], peak=3)

    assert lines[0] == "istek 4, aynı anda akan en çok 3"
    assert lines[1] == "hata 1 (%25.0) {'ok': 3, '503 service_unavailable': 1}"


def test_akistaki_olaylar_okunur_ping_atlanir() -> None:
    async def lines() -> AsyncIterator[str]:
        for line in ("event: delta", 'data: {"text": "bir"}', "", ": ping", "event: done"):
            yield line
        yield 'data: {"finish_reason": "stop"}'

    async def read() -> list[tuple[str, dict[str, str]]]:
        return [event async for event in events(lines())]

    assert asyncio.run(read()) == [("delta", {"text": "bir"}), ("done", {"finish_reason": "stop"})]


def test_betik_katalogdaki_yavas_modeli_kullanir() -> None:
    seed = (ROOT / "services/model/model_service/seed.py").read_text(encoding="utf-8")
    provider = (ROOT / "infra/fake-provider/server.py").read_text(encoding="utf-8")

    after = seed.split(load_test.SLOW_MODEL)[1]
    assert '"fake-slow"' in after.split("FakeModel(")[0]
    assert f"\nWORDS = {load_test.WORDS}\n" in provider


def test_sahte_kullanici_guncel_metinleri_onaylamis_olur() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    identity = (ROOT / "infra/load-test/identity.py").read_text(encoding="utf-8")

    consents = compose["services"]["chat"]["environment"]["REQUIRED_CONSENTS"]
    assert f'"REQUIRED_CONSENTS", "{consents}"' in identity


def test_kredi_ozeti_yanlis_dusen_ve_ayrilmis_kalan_krediyi_sayar() -> None:
    balances = [
        Balance(answered=True, available=498_000, reserved=0),
        Balance(answered=False, available=500_000, reserved=0),
        # Cevap geldi ama kredi düşmedi.
        Balance(answered=True, available=500_000, reserved=0),
        # Cevap gelmedi ama kredi düştü.
        Balance(answered=False, available=498_000, reserved=0),
        # Ayrılan kredi geri dönmedi.
        Balance(answered=False, available=440_000, reserved=60_000),
    ]

    assert credit_summary(balances) == "kredi: düşen 3, ayrılmış kalan 1, yanlış 3"


def test_deneme_kredi_servislerini_de_acar() -> None:
    readme = (ROOT / "infra/load-test/README.md").read_text(encoding="utf-8")
    routes = (ROOT / "infra/load-test/traefik/routes.yml").read_text(encoding="utf-8")

    (start,) = [line for line in readme.splitlines() if line.startswith("yuk up -d traefik")]
    assert {"billing", "billing-worker"} <= set(start.split())
    assert "http://billing:8000" in routes
