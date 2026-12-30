"""Her servis /status ucunu kendi parçalarıyla açar: Redis'i ve giden kutusu olan doğru mu?"""

import pytest
from fastapi.testclient import TestClient
from service_apps import APPS

USES_REDIS = {"chat", "model"}
PUBLISHES_EVENTS = {"account", "chat", "model", "media-jobs"}


@pytest.mark.parametrize("service", sorted(APPS))
def test_servis_yalnizca_kullandigi_parcalari_soyler(service: str) -> None:
    # Hiçbir adreste bir şey çalışmıyor, bu yüzden kullanılan her parça ulaşılamıyor görünür.
    response = TestClient(APPS[service]()).get("/status")

    assert response.status_code == 200
    assert response.json() == {
        "database": "unreachable",
        "redis": "unreachable" if service in USES_REDIS else None,
        "publishes_events": service in PUBLISHES_EVENTS,
        "outbox": None,
    }
