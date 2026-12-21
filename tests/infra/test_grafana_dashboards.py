"""Grafana panolarının sorduğu ölçümleri servislerin gerçekten gönderdiğini dener.

Bir ölçümün adı kodda değişirse pano hata vermez, yalnızca "Veri yok" gösterir.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DASHBOARDS = ROOT / "infra" / "otel-lgtm" / "dashboards"
# Prometheus birimi adın sonuna ekler: codit.outbox.oldest_delay + s.
UNIT_SUFFIXES = {"s": "_seconds"}


def _sent_metrics() -> set[str]:
    declared = re.compile(r'LatestGauge\(\s*"(codit\.[\w.]+)",\s*unit="([^"]+)"')
    sources = [*ROOT.glob("libs/platform/codit_platform/*.py"), *ROOT.glob("services/*/*/**/*.py")]
    return {
        name.replace(".", "_") + UNIT_SUFFIXES.get(unit, "")
        for source in sources
        for name, unit in declared.findall(source.read_text(encoding="utf-8"))
    }


def test_panonun_sordugu_her_olcum_gonderiliyor() -> None:
    asked = {
        name
        for path in DASHBOARDS.glob("*.json")
        for panel in json.loads(path.read_text(encoding="utf-8"))["panels"]
        for target in panel["targets"]
        for name in re.findall(r"codit_\w+", target["expr"])
    }
    assert asked
    assert asked <= _sent_metrics()


def test_panonun_aradigi_her_log_satiri_kodda_yaziliyor() -> None:
    """Olay adı kodda değişirse Loki kartı hata vermez, hep 0 gösterir, yanlışlıkla yeşil kalır."""
    searched = {
        name
        for path in DASHBOARDS.glob("*.json")
        for panel in json.loads(path.read_text(encoding="utf-8"))["panels"]
        for target in panel["targets"]
        if target["datasource"]["type"] == "loki"
        for name in re.findall(r'\|= "([^"]+)"', target["expr"])
    }
    sources = "\n".join(
        path.read_text(encoding="utf-8") for path in ROOT.glob("services/*/*/**/*.py")
    )
    assert searched
    assert {name for name in searched if f'"{name}"' not in sources} == set()
