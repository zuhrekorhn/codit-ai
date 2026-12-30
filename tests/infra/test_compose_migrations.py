"""compose.yaml'daki migration adımlarını denetler.

migrations/ klasörü olan her servisin compose'da bir "<ad>-migrate" adımı olmalı.
Bu adım servisin kendi imajıyla alembic'i çalıştırır ve kapanır. Aynı imajdan açılan
uzun süreli parçalar (API ve worker) bu adım başarıyla bitmeden açılmamalı.
Yoksa servis, tabloları henüz kurulmamış bir veritabanına bağlanır.

Tabloların sahibi olan kullanıcıyı yalnızca bu adım kullanır. Servisler az yetkili ikinci
kullanıcıyla bağlanır (ADR 0008).
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "compose.yaml"
SERVICES_DIR = ROOT / "services"

SERVICES_WITH_MIGRATIONS = sorted(
    path.parent.name for path in SERVICES_DIR.glob("*/migrations") if path.is_dir()
)


def _compose_services() -> dict[str, Any]:
    compose = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))
    services: dict[str, Any] = compose["services"]
    return services


def _dockerfile(service: dict[str, Any]) -> str | None:
    build = service.get("build")
    if not isinstance(build, dict):
        return None
    dockerfile = build.get("dockerfile")
    return dockerfile if isinstance(dockerfile, str) else None


def test_migrationi_olan_servisler_bulunur() -> None:
    # glob boş dönerse aşağıdaki testler hiç çalışmadan geçerdi.
    assert "chat" in SERVICES_WITH_MIGRATIONS


@pytest.mark.parametrize("name", SERVICES_WITH_MIGRATIONS)
def test_her_servisin_migrate_adimi_var(name: str) -> None:
    services = _compose_services()
    migrate = services.get(f"{name}-migrate")
    assert migrate is not None, f"compose.yaml'da {name}-migrate adımı yok"

    assert _dockerfile(migrate) == f"services/{name}/Dockerfile"
    assert migrate["command"][:2] == ["alembic", "-c"]
    assert migrate["command"][-2:] == ["upgrade", "head"]
    assert migrate["depends_on"]["postgres"]["condition"] == "service_healthy"
    assert migrate["restart"] == "no"
    # Migrate adımı veritabanına tabloların sahibi olan kullanıcıyla bağlanır.
    env_name = f"{name.upper().replace('-', '_')}_DATABASE_URL"
    assert f"://{name.replace('-', '_')}:" in migrate["environment"][env_name]


@pytest.mark.parametrize("name", SERVICES_WITH_MIGRATIONS)
def test_servis_parcalari_migrate_bitmeden_acilmaz(name: str) -> None:
    services = _compose_services()
    dockerfile = f"services/{name}/Dockerfile"
    long_running = [
        key
        for key, service in services.items()
        if _dockerfile(service) == dockerfile and key != f"{name}-migrate"
    ]
    assert long_running, f"{dockerfile} imajından açılan bir parça yok"

    for key in long_running:
        depends_on = services[key].get("depends_on", {})
        condition = depends_on.get(f"{name}-migrate", {}).get("condition")
        assert condition == "service_completed_successfully", (
            f"{key}, {name}-migrate bitmeden açılıyor"
        )
        database = name.replace("-", "_")
        url = services[key]["environment"][f"{database.upper()}_DATABASE_URL"]
        password = f"{database.upper()}_APP_DB_PASSWORD"
        assert re.fullmatch(
            rf"postgresql\+psycopg://{database}_app:\$\{{{password}\}}@postgres:5432/{database}",
            url,
        ), f"{key} az yetkili kullanıcıyla bağlanmıyor"


@pytest.mark.parametrize("path", [COMPOSE_FILE, ROOT / "infra/load-test/compose.yaml"])
def test_sahip_kullanicinin_parolasini_yalnizca_migrate_alir(path: Path) -> None:
    # Yük denemesinin dosyasındaki !override ve !reset etiketleri burada önemsiz.
    text = re.sub(r"!(override|reset)\b", "", path.read_text(encoding="utf-8"))
    names = "|".join(name.replace("-", "_").upper() for name in SERVICES_WITH_MIGRATIONS)
    owner_password = re.compile(rf"\$\{{({names})_DB_PASSWORD\b")

    holders = {
        key
        for key, service in yaml.safe_load(text)["services"].items()
        if owner_password.search(str(service))
    }

    # postgres boş kurulumda kullanıcıları açarken hepsinin parolasını bilir.
    assert holders <= {"postgres", *(f"{name}-migrate" for name in SERVICES_WITH_MIGRATIONS)}
