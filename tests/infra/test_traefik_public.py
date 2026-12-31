"""Canlıda dışarıya nelerin açıldığını denetler (infra/traefik/prod/).

Traefik'in iki tarafı var. İç giriş (web) servislerin adreslerini taşır ve sunucuya hiç açılmaz.
Dış giriş (public) yalnızca siteyi, paneli ve giriş sayfalarını taşır.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

TRAEFIK = Path(__file__).resolve().parents[2] / "infra" / "traefik"
PATH_PREFIX = re.compile(r"PathPrefix\(`([^`]+)`\)")


def _load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load((TRAEFIK / name).read_text(encoding="utf-8"))
    return loaded


ROUTERS: dict[str, Any] = _load("prod/public.yml")["http"]["routers"]
ENTRY_POINTS: dict[str, Any] = _load("prod/traefik.yml")["entryPoints"]


def test_alan_adlari_traefike_verilen_ayarlardan_gelir() -> None:
    """Traefik {{ }} içini, açıklama satırında bile, kod sayar. Anlamadığı tek bir parça yüzünden
    dosyanın tamamını okumaz, sağlık kontrolü ise yeşil kalır."""
    text = (TRAEFIK / "prod/public.yml").read_text(encoding="utf-8")
    compose = (TRAEFIK.parents[1] / "compose.prod.yaml").read_text(encoding="utf-8")
    given = compose.split("\n  traefik:\n")[1].split("\n    ports:")[0]

    for code in re.findall(r"\{\{(.*?)\}\}", text):
        name = re.search(r'env "(\w+)"', code)
        assert name, f"boş ya da ayar okumayan parça: {code!r}"
        assert f"{name[1]}: " in given


def test_disariya_yalnizca_uc_adres_acik() -> None:
    assert set(ROUTERS) == {"site", "panel", "login"}
    assert {router["service"] for router in ROUTERS.values()} == {"site", "panel", "keycloak"}


@pytest.mark.parametrize("name", ["site", "panel", "login"])
def test_dis_adres_yalnizca_https_ile_ve_kendi_adiyla_acilir(name: str) -> None:
    router = ROUTERS[name]

    assert router["entryPoints"] == ["public"]
    assert router["tls"] == {}
    assert router["rule"].startswith("Host(`")


def test_servislerin_adresleri_dis_giriste_yok() -> None:
    internal = _load("dynamic/routes.yml")["http"]["routers"]

    assert {point for router in internal.values() for point in router["entryPoints"]} == {"web"}
    # Giriş noktası yazılmayan bir yönlendirici bütün girişlerde açılırdı.
    assert all(router.get("entryPoints") for router in internal.values())


@pytest.mark.parametrize(
    "path",
    [
        "/realms/codit/protocol/openid-connect/auth",
        "/realms/codit/login-actions/action-token",
        "/realms/codit/.well-known/openid-configuration",
        "/resources/abc12/login/codit/css/login.css",
    ],
)
def test_giris_sayfalari_acik(path: str) -> None:
    assert _is_public(path)


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/admin/master/console/",
        "/admin/realms/codit/users",
        "/realms/master/protocol/openid-connect/token",
        "/realms/codit-baska/protocol/openid-connect/auth",
        "/realms/codit/clients-registrations/default",
        "/realms/codit/account/",
        "/metrics",
        "/health",
    ],
)
def test_keycloakin_gerisi_kapali(path: str) -> None:
    assert not _is_public(path)


def _is_public(path: str) -> bool:
    prefixes = PATH_PREFIX.findall(ROUTERS["login"]["rule"])
    assert prefixes
    return any(path.startswith(prefix) for prefix in prefixes)


def test_yonetim_ekrani_kapali_ve_http_httpse_gider() -> None:
    static = _load("prod/traefik.yml")

    assert "api" not in static
    target = ENTRY_POINTS["public-http"]["http"]["redirections"]["entryPoint"]
    assert target == {"to": ":443", "scheme": "https"}


def test_sertifikasi_olmayan_ad_baglanamaz() -> None:
    """Kapalı olsaydı Traefik kendi ürettiği sertifikayı verir, eksik sertifika fark edilmezdi."""
    assert _load("prod/public.yml")["tls"]["options"]["default"] == {
        "minVersion": "VersionTLS12",
        "sniStrict": True,
    }
