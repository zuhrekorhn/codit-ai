"""Canlı ayarları denetler: compose.yaml'ın üstüne compose.prod.yaml binince ne çıkıyor?

Dosyaları ayrı ayrı okumak yetmez, çünkü yerelden gelen bir parça birleşmiş halde kalabilir.
Bu yüzden testler docker compose'un birleştirdiği sonuca bakar. Konteyner açılmaz.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "infra" / "traefik" / "prod"
EXAMPLE = ROOT / ".env.production.example"
FILES = ("compose.yaml", "compose.prod.yaml")
COMMIT = "0123456789abcdef0123456789abcdef01234567"

OURS = ("account", "billing", "chat", "media-jobs", "model", "usage")
UIS = ("web", "admin")
# Canlıda açılan her şey. Yeni bir parça buraya bilerek eklenir.
ALLOWED_SERVICES = {
    "postgres",
    "redis",
    "rabbitmq",
    "rabbitmq-setup",
    "traefik",
    "keycloak",
    "litellm",
    "litellm-keys",
    *UIS,
    *OURS,
    *(f"{name}-migrate" for name in OURS),
    *(f"{name}-worker" for name in OURS),
}
# Makineye açılan portlar. Dışarıya yalnızca Traefik'in iki girişi açık. Keycloak'a doğrudan
# yalnızca sunucunun kendisinden ulaşılır (scripts/keycloak_admin.py).
ALLOWED_PORTS = {
    ("keycloak", "127.0.0.1", "8080", 8080),
    ("traefik", "0.0.0.0", "80", 8000),  # noqa: S104 (dinlenen adres değil)
    ("traefik", "0.0.0.0", "443", 443),  # noqa: S104 (dinlenen adres değil)
}
# Yalnızca yerelde anlamı olan değerler.
LOCAL_VALUES = ("mailpit", "otel-lgtm", "fake-provider", "codit.test")

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="docker compose ister")


def _example() -> dict[str, str]:
    lines = EXAMPLE.read_text(encoding="utf-8").splitlines()
    pairs = (line.partition("=") for line in lines if line and not line.startswith("#"))
    return {name: value for name, _, value in pairs}


def _compose(settings: dict[str, str], folder: Path) -> subprocess.CompletedProcess[str]:
    env_file = folder / "canli.env"
    env_file.write_text("\n".join(f"{k}={v}" for k, v in settings.items()), encoding="utf-8")
    # Kabuktaki değişkenler dosyadakini ezer. Testin sonucu bilgisayara göre değişmesin.
    environment = {k: v for k, v in os.environ.items() if k not in settings}
    environment.pop("COMPOSE_ENV_FILES", None)
    command = ["docker", "compose", "--env-file", str(env_file), "--project-directory", str(ROOT)]
    return subprocess.run(  # noqa: S603 - argümanlar bu dosyadan gelir
        [*command, "config", "--format", "json"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _filled() -> dict[str, str]:
    """Örnek dosya, boş bırakılan yerleri doldurulmuş halde."""
    filled = {name: value or f"deneme-{name.lower()}" for name, value in _example().items()}
    return filled | {"IMAGE_TAG": COMMIT}


@pytest.fixture(scope="module")
def services(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    result = _compose(_filled(), tmp_path_factory.mktemp("canli"))
    assert result.returncode == 0, result.stderr
    found: dict[str, Any] = json.loads(result.stdout)["services"]
    return found


def test_yalnizca_izin_verilen_parcalar_acilir(services: dict[str, Any]) -> None:
    assert set(services) == ALLOWED_SERVICES


def test_yalnizca_izin_verilen_portlar_acilir(services: dict[str, Any]) -> None:
    ports = {
        (name, port.get("host_ip"), port["published"], port["target"])
        for name, service in services.items()
        for port in service.get("ports", [])
    }

    assert ports == ALLOWED_PORTS


@pytest.mark.parametrize("name", OURS)
def test_servisler_secilen_surumun_hazir_imajiyla_acilir(
    services: dict[str, Any], name: str
) -> None:
    for part in (name, f"{name}-migrate", f"{name}-worker"):
        assert services[part]["image"] == f"ghcr.io/zuhrekorhn/codit-ai/{name}:{COMMIT}"


@pytest.mark.parametrize("name", UIS)
def test_site_ve_panel_de_ayni_surumle_acilir(services: dict[str, Any], name: str) -> None:
    assert services[name]["image"] == f"ghcr.io/zuhrekorhn/codit-ai/{name}:{COMMIT}"


@pytest.mark.parametrize("name", UIS)
def test_arayuz_butun_ayarlarini_alir(services: dict[str, Any], name: str) -> None:
    """Eksik ayar yalnızca ilk istekte hata verir, konteyner sağlıklı görünmeye devam eder."""
    code = (ROOT / "packages/bff/src/config.ts").read_text(encoding="utf-8")
    code += (ROOT / "apps" / name / "lib/bff.ts").read_text(encoding="utf-8")
    needed = set(re.findall(r'(?:required\(|appUrl: |sessionSecret: |clientSecret: )"(\w+)"', code))

    assert len(needed) == 5
    assert needed <= set(services[name]["environment"])


def test_ziyaretcinin_adresi_yalnizca_arayuzden_kabul_edilir(services: dict[str, Any]) -> None:
    """Traefik ve Keycloak, X-Forwarded-For'u yalnızca bu sabit adreslerden kabul eder."""
    fixed = {
        name: service["networks"]["default"]["ipv4_address"]
        for name, service in services.items()
        if "ipv4_address" in ((service.get("networks") or {}).get("default") or {})
    }
    traefik = yaml.safe_load((PUBLIC / "traefik.yml").read_text(encoding="utf-8"))
    entries = traefik["entryPoints"]

    assert set(fixed) == {"traefik", *UIS}
    assert entries["web"]["forwardedHeaders"]["trustedIPs"] == [fixed[name] for name in UIS]
    # Dış girişte önümüzde sunucu yok. Ziyaretçinin yazdığı başlık silinir.
    assert not any("forwardedHeaders" in entries[name] for name in ("public-http", "public"))
    assert services["keycloak"]["environment"]["KC_PROXY_TRUSTED_ADDRESSES"] == fixed["traefik"]
    assert {services[name]["environment"]["CLIENT_IP_HEADER"] for name in UIS} == {
        "x-forwarded-for"
    }


def test_keycloak_canli_modda_calisir(services: dict[str, Any]) -> None:
    keycloak = services["keycloak"]

    assert keycloak["command"] == ["start", "--import-realm"]
    assert keycloak["environment"]["KC_HOSTNAME"].startswith("https://")


def test_sunucuda_imaj_derlenmez(services: dict[str, Any]) -> None:
    assert [name for name, service in services.items() if "build" in service] == []


def test_her_parcanin_log_siniri_var(services: dict[str, Any]) -> None:
    for name, service in services.items():
        options = service.get("logging", {}).get("options", {})
        assert options == {"max-size": "10m", "max-file": "5"}, name


def test_yerelin_degerleri_canliya_gecmez(services: dict[str, Any]) -> None:
    found = {value for value in LOCAL_VALUES if value in json.dumps(services)}
    # Servislerin ortam değişkenlerinde sunucunun kendi adresi de olmamalı.
    loopback = [
        f"{name}: {key}"
        for name, service in services.items()
        for key, value in (service.get("environment") or {}).items()
        if re.search(r"127\.0\.0\.1|localhost", str(value))
    ]

    assert found == set()
    assert loopback == []


def test_test_kullanicilari_ve_parolayla_token_veren_istemci_yok(
    services: dict[str, Any],
) -> None:
    keycloak = services["keycloak"]

    assert not any("codit-users" in volume["source"] for volume in keycloak["volumes"])
    assert "KEYCLOAK_TEST_USER_PASSWORD" not in keycloak["environment"]
    assert keycloak["environment"]["KEYCLOAK_DEV_CLIENT_ENABLED"] == "false"


def test_servisler_tokeni_keycloakin_dis_adresiyle_dogrular(services: dict[str, Any]) -> None:
    address = services["keycloak"]["environment"]["KC_HOSTNAME"]
    issuers = {
        service["environment"]["KEYCLOAK_ISSUER"]
        for service in services.values()
        if "KEYCLOAK_ISSUER" in (service.get("environment") or {})
    }

    assert issuers == {f"{address}/realms/codit"}


def test_litellmin_canli_dosyasinda_sahte_model_yok(services: dict[str, Any]) -> None:
    (volume,) = services["litellm"]["volumes"]
    config = Path(volume["source"])
    models = yaml.safe_load(config.read_text(encoding="utf-8"))["model_list"]

    assert config.name == "config.prod.yaml"
    assert models
    assert [m["model_name"] for m in models if "fake" in str(m)] == []


@pytest.mark.parametrize("name", ["model", "model-worker", "media-jobs"])
def test_litellme_baglanan_servis_anahtarini_bekler(services: dict[str, Any], name: str) -> None:
    """Beklemezse ilk açılışta LiteLLM'den 401 alır."""
    condition = services[name]["depends_on"]["litellm-keys"]["condition"]

    assert condition == "service_completed_successfully"


def test_bos_birakilan_ayarla_acilmaz(tmp_path: Path) -> None:
    """Örnek dosyada boş duran her ayar zorunludur. Biri unutulursa compose adını söyler."""
    text = "".join((ROOT / name).read_text(encoding="utf-8") for name in FILES)
    empty = [name for name, value in _example().items() if not value]

    assert [name for name in empty if f"${{{name}:?" not in text] == []
    result = _compose(_filled() | {"IMAGE_TAG": ""}, tmp_path)
    assert result.returncode != 0
    assert "IMAGE_TAG" in result.stderr


def test_ornek_dosyada_butun_ayarlar_var() -> None:
    used = {
        variable
        for name in FILES
        for variable in re.findall(
            r"(?<!\$)\$\{([A-Z_0-9]+)", (ROOT / name).read_text(encoding="utf-8")
        )
    }
    # Canlıda seçilemeyenler: test kullanıcısı yok, parolayla token veren istemci hep kapalı ve
    # e-posta sunucusu hep parola istiyor.
    local_only = {
        "KEYCLOAK_TEST_USER_PASSWORD",
        "KEYCLOAK_DEV_CLIENT_ENABLED",
        "KEYCLOAK_SMTP_AUTH",
    }
    compose_itself = {"COMPOSE_FILE", "COMPOSE_PATH_SEPARATOR", "COMPOSE_PROFILES"}

    assert set(_example()) == (used - local_only) | compose_itself
