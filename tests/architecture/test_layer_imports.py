"""Katman kurallarını dener: her katmana yasak bir import koyar, ruff'ın yakalamasını bekler.

Kurallar docs/CONTRIBUTING.md'de, yasak listeleri services/*/<paket>/<katman>/ruff.toml
dosyalarında. Dosya yazılmaz, deneme kodu ruff'a standart girdiden verilir.

İç katmanlarda (domain, application, ports) servisin ve libs/platform'un bütün bağımlılıkları
yasaktır. Liste pyproject.toml dosyalarından okunur. Bu yüzden yeni bir bağımlılık eklenince
yasak listesine de yazılana kadar bu test kırmızı kalır.
"""

import json
import re
import subprocess
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = sorted(path.parent for path in ROOT.glob("services/*/*_service/main.py"))
LAYERS = ("api", "domain", "application", "ports", "adapters")

# Servisin kendi katmanlarından hangilerinin import edilebileceği.
ALLOWED_LAYERS = {
    "domain": {"domain"},
    "ports": {"domain", "ports"},
    "application": {"domain", "ports", "application"},
    "api": {"domain", "ports", "application", "api"},
}
# Kurulu her paketin import adı ve paket adı.
DISTRIBUTIONS = packages_distributions()
INNER_LAYERS = ("domain", "ports", "application")

# api HTTP'yi bilir, ama veritabanına, kuyruğa ve başka servislere kendisi gitmez.
API_FORBIDDEN = {
    "aio_pika",
    "alembic",
    "httpx2",
    "psycopg",
    "redis",
    "sqlalchemy",
    "codit_platform.audit",
    "codit_platform.audit_router",
    "codit_platform.cleanup",
    "codit_platform.consumer",
    "codit_platform.db",
    "codit_platform.http_client",
    "codit_platform.migrations",
    "codit_platform.outbox",
    "codit_platform.outbox_relay",
    "codit_platform.rate_limit",
}


def _dependency_modules(pyproject: Path) -> set[str]:
    """pyproject.toml'daki bağımlılıkların import adları (ör. aio-pika için aio_pika)."""
    with pyproject.open("rb") as file:
        requirements = tomllib.load(file)["project"]["dependencies"]
    names = {_normalize(re.split(r"[\[<>=~!; ]", item)[0]) for item in requirements}
    modules = {
        module
        for module, distributions in DISTRIBUTIONS.items()
        if names & {_normalize(name) for name in distributions}
    }
    return {module for module in modules if not module.startswith("_")}


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _banned(package: Path, layer: str, modules: set[str]) -> set[str]:
    """Verilen modüllerden ruff'ın bu katmanda yasakladıkları."""
    ordered = sorted(modules)
    result = subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
        [
            *(sys.executable, "-m", "ruff", "check", "--select", "TID251"),
            *("--output-format", "json", "--stdin-filename", str(package / layer / "deneme.py")),
            "-",
        ],
        input="".join(f"import {module}\n" for module in ordered),
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return {ordered[item["location"]["row"] - 1] for item in json.loads(result.stdout)}


def test_butun_servisler_bulunur() -> None:
    assert {"account_service", "chat_service"} <= {package.name for package in PACKAGES}


@pytest.mark.parametrize("package", PACKAGES, ids=lambda package: package.name)
@pytest.mark.parametrize("layer", INNER_LAYERS)
def test_is_kurali_katmanlari_altyapiyi_import_edemez(package: Path, layer: str) -> None:
    modules = (
        _dependency_modules(ROOT / "libs/platform/pyproject.toml")
        | _dependency_modules(package.parent / "pyproject.toml")
        # starlette fastapi ile gelir, codit_platform ise altyapının kendisidir.
        | {"starlette", "codit_platform"}
    )
    assert {"fastapi", "sqlalchemy", "aio_pika", "httpx2"} <= modules

    assert modules - _banned(package, layer, modules) == set()


@pytest.mark.parametrize("package", PACKAGES, ids=lambda package: package.name)
def test_api_veritabanina_ve_kuyruga_gidemez(package: Path) -> None:
    assert _banned(package, "api", API_FORBIDDEN) == API_FORBIDDEN


@pytest.mark.parametrize("package", PACKAGES, ids=lambda package: package.name)
def test_api_http_araclarini_kullanabilir(package: Path) -> None:
    assert _banned(package, "api", {"fastapi", "starlette", "codit_platform.health"}) == set()


@pytest.mark.parametrize("package", PACKAGES, ids=lambda package: package.name)
@pytest.mark.parametrize("layer", sorted(ALLOWED_LAYERS))
def test_katmanlar_yalnizca_izinli_katmanlari_gorur(package: Path, layer: str) -> None:
    every = {f"{package.name}.{name}" for name in LAYERS}
    allowed = {f"{package.name}.{name}" for name in ALLOWED_LAYERS[layer]}

    assert _banned(package, layer, every) == every - allowed
