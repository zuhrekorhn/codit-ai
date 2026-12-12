"""Keycloak realm dosyası: servis istemcileri yalnızca client credentials ile token alır.

Servislerin birbirini çağırırken kullandığı istemciler contracts/openapi/README.md'deki
5. bölüme uymalı. Token'da çağıranın adı (azp) yazar ve hedef (aud) codit-api olur.
"""

import json
from pathlib import Path
from typing import Any

import pytest

REALM = Path(__file__).resolve().parents[2] / "infra" / "keycloak" / "realm" / "codit-realm.json"
SERVICE_CLIENTS = ["chat"]


def _client(client_id: str) -> dict[str, Any]:
    realm = json.loads(REALM.read_text(encoding="utf-8"))
    (client,) = [c for c in realm["clients"] if c["clientId"] == client_id]
    return dict(client)


@pytest.mark.parametrize("client_id", SERVICE_CLIENTS)
def test_servis_istemcisi_yalnizca_client_credentials_ile_token_alir(client_id: str) -> None:
    client = _client(client_id)

    assert client["publicClient"] is False
    assert client["serviceAccountsEnabled"] is True
    assert client["standardFlowEnabled"] is False
    assert client["directAccessGrantsEnabled"] is False
    assert client["implicitFlowEnabled"] is False


@pytest.mark.parametrize("client_id", SERVICE_CLIENTS)
def test_servis_istemcisinin_sirri_dosyada_yazmaz(client_id: str) -> None:
    secret = _client(client_id)["secret"]

    assert secret == f"${{KEYCLOAK_{client_id.upper().replace('-', '_')}_CLIENT_SECRET}}"


@pytest.mark.parametrize("client_id", SERVICE_CLIENTS)
def test_servis_tokeninin_hedefi_codit_api(client_id: str) -> None:
    mappers = _client(client_id)["protocolMappers"]
    audiences = [
        m["config"]["included.custom.audience"]
        for m in mappers
        if m["protocolMapper"] == "oidc-audience-mapper"
    ]

    assert audiences == ["codit-api"]


def _claims(client_id: str) -> set[str]:
    mappers = _client(client_id).get("protocolMappers", [])
    return {m["config"]["claim.name"] for m in mappers if "claim.name" in m["config"]}


def test_roles_yalnizca_kullanici_tokeninda_bulunur() -> None:
    """Servisler kullanıcı token'ını servis token'ından roles ile ayırır (codit_platform.auth)."""
    for client_id in ("codit-web", "codit-dev"):
        assert {"uid", "wids", "roles"} <= _claims(client_id)
    for client_id in SERVICE_CLIENTS:
        assert _claims(client_id).isdisjoint({"uid", "wids", "roles"})
