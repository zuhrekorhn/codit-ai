"""Traefik'in yönlendirme tablosunu sözleşmelerle karşılaştırır.

Sözleşmedeki (contracts/openapi/*.yaml) her dış uç tam olarak bir yönlendiriciye
uymalı ve o yönlendirici uçun kendi servisine gitmeli. /internal/ uçları, /health ve /ready
hiçbir yönlendiriciye uymamalı, çünkü dışarıya açılmazlar.

Sözleşmesi yazılmış ama kodu henüz yazılmamış bir servisin dış uçları hiçbir
yönlendiriciye uymamalı. Servisin paketi yazıldığı anda test, uçların o servise gitmesini ister.

Traefik kurallarının yalnızca Path, PathPrefix ve PathRegexp ile || bağlacı
kullanılan biçimini anlıyorum. Başka bir biçim yazılırsa test bunu söyleyip düşer.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
OPENAPI_DIR = ROOT / "contracts" / "openapi"
ROUTES_FILE = ROOT / "infra" / "traefik" / "dynamic" / "routes.yml"
SERVICES = ROOT / "services"

# Sözleşmesi olan ama kodu henüz yazılmamış servisler ve yazılınca oluşacak paketleri.
# tests/contracts/test_openapi_matches_code.py aynı listeyi tutar.
NOT_WRITTEN_YET = {"media-jobs": "media_jobs_service"}

MATCHER = re.compile(r"(Path|PathPrefix|PathRegexp)\(`([^`]+)`\)")


def _rule_to_regex(rule: str) -> re.Pattern[str]:
    parts = []
    for piece in rule.split("||"):
        found = MATCHER.fullmatch(piece.strip())
        if found is None:
            pytest.fail(f"Bu test şu kural parçasını anlamıyor: {piece.strip()!r}")
        kind, value = found.groups()
        if kind == "Path":
            parts.append(re.escape(value) + "$")
        elif kind == "PathPrefix":
            parts.append(re.escape(value))
        else:
            parts.append(value.removeprefix("^"))
    return re.compile("^(?:" + "|".join(parts) + ")")


def _routers() -> dict[str, tuple[re.Pattern[str], str]]:
    config: dict[str, Any] = yaml.safe_load(ROUTES_FILE.read_text(encoding="utf-8"))
    return {
        name: (_rule_to_regex(router["rule"]), router["service"])
        for name, router in config["http"]["routers"].items()
    }


def _contract_paths() -> list[tuple[str, str]]:
    """Sözleşmelerdeki bütün yollar ve servisleri. {id} gibi yer tutucular örnek değerle dolar."""
    paths = []
    for file in sorted(OPENAPI_DIR.glob("*.yaml")):
        spec: dict[str, Any] = yaml.safe_load(file.read_text(encoding="utf-8"))
        for path in spec.get("paths") or {}:
            paths.append((re.sub(r"\{[^}]+\}", "ornek-1", path), file.stem))
    return paths


def _matching_services(path: str) -> list[str]:
    return [service for regex, service in _routers().values() if regex.match(path)]


PUBLIC = [(p, s) for p, s in _contract_paths() if not p.startswith("/internal/")]
INTERNAL = [p for p, _ in _contract_paths() if p.startswith("/internal/")]


def test_sozlesmelerde_dis_uc_var() -> None:
    assert PUBLIC, "Sözleşmelerde hiç dış uç bulunamadı, test boşuna geçerdi."


def _is_written(service: str) -> bool:
    package = NOT_WRITTEN_YET.get(service)
    return package is None or (SERVICES / service / package).exists()


@pytest.mark.parametrize(("path", "service"), PUBLIC)
def test_dis_uc_kendi_servisine_gider(path: str, service: str) -> None:
    expected = [service] if _is_written(service) else []
    assert _matching_services(path) == expected


@pytest.mark.parametrize("path", [*INTERNAL, "/health", "/ready", "/internal/yeni-uc"])
def test_ic_uclar_disariya_acilmaz(path: str) -> None:
    assert _matching_services(path) == []


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/v1/messages",  # /v1/me ile başlıyor ama account'un değil
        "/v1/meta",
        "/v1/modelsx",
        "/v1/workspaces/ornek-1/baska-bir-sey",
        "/v1/trial",
    ],
)
def test_tabloda_olmayan_yol_hicbir_yere_gitmez(path: str) -> None:
    assert _matching_services(path) == []
