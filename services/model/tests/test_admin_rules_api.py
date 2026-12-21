"""Yönlendirme kuralı uçları: gerçek uygulama ve PostgreSQL ile."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, text
from sqlalchemy.exc import ProgrammingError

from model_service.adapters.tables import routing_rules
from model_service.seed import FAKE_MODEL_ID, SYSTEM_USER_ID

pytestmark = pytest.mark.usefixtures("seeded")
MODELS = "/v1/admin/models"
URL = "/v1/admin/routing-rules"


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def _rules(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get(URL).json()["items"]
    return items


def _task_types(client: TestClient) -> list[str]:
    return [rule["task_type"] for rule in _rules(client)]


def _audit_logs(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get("/v1/admin/model/audit-logs").json()["items"]
    return items


@pytest.fixture
def slow_id(seeded: None, admin_client: TestClient) -> str:
    """Başlangıçta hiçbir kuralda kullanılmayan aktif model."""
    items = admin_client.get(MODELS).json()["items"]
    return next(str(model["id"]) for model in items if model["code"] == "fake-slow")


@pytest.fixture
def coding(empty_database_url: str, slow_id: str) -> None:
    """Silinebilen bir kural: ana modeli fake-slow, yedeği fake-chat."""
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        connection.execute(
            insert(routing_rules).values(
                id=uuid.uuid4(),
                task_type="coding",
                primary_model_id=uuid.UUID(slow_id),
                fallback_model_id=FAKE_MODEL_ID,
                updated_by=SYSTEM_USER_ID,
                updated_at=datetime(2026, 12, 14, tzinfo=UTC),
            )
        )
    engine.dispose()


# Liste


@pytest.mark.usefixtures("coding")
def test_kurallar_gorev_turune_gore_sirali_doner(admin_client: TestClient, slow_id: str) -> None:
    coding, default, image, trial = _rules(admin_client)

    assert coding == {
        "task_type": "coding",
        "primary_model_id": slow_id,
        "fallback_model_id": str(FAKE_MODEL_ID),
        "updated_by": str(SYSTEM_USER_ID),
        "updated_at": "2026-12-14T00:00:00Z",
    }
    assert (default["task_type"], image["task_type"], trial["task_type"]) == (
        "default",
        "image",
        "trial",
    )
    assert (default["primary_model_id"], default["fallback_model_id"]) == (str(FAKE_MODEL_ID), None)


# Silme


@pytest.mark.usefixtures("coding")
def test_kural_silinir_ve_kayda_yazilir(
    admin_client: TestClient, admin_id: uuid.UUID, slow_id: str
) -> None:
    response = admin_client.delete(f"{URL}/coding")

    assert (response.status_code, response.content) == (204, b"")
    assert _task_types(admin_client) == ["default", "image", "trial"]
    (log,) = _audit_logs(admin_client)
    assert (log["action"], log["target_type"], log["target_id"]) == (
        "routing_rule.deleted",
        "routing_rule",
        "coding",
    )
    assert log["actor_user_id"] == str(admin_id)
    assert log["before"] == {
        "primary_model_id": slow_id,
        "fallback_model_id": str(FAKE_MODEL_ID),
    }
    assert log["after"] is None


@pytest.mark.usefixtures("coding")
def test_kurali_silinen_model_kapatilabilir(admin_client: TestClient, slow_id: str) -> None:
    path = f"{MODELS}/{slow_id}/deactivate"
    assert _code(admin_client.post(path)) == (409, "model_in_use")

    admin_client.delete(f"{URL}/coding")

    assert admin_client.post(path).status_code == 200


@pytest.mark.parametrize("task_type", ["default", "trial"])
def test_default_ve_trial_silinemez(admin_client: TestClient, task_type: str) -> None:
    assert _code(admin_client.delete(f"{URL}/{task_type}")) == (409, "rule_required")
    assert _task_types(admin_client) == ["default", "image", "trial"]
    assert _audit_logs(admin_client) == []


@pytest.mark.usefixtures("coding")
def test_olmayan_kural_404_alir_ve_digerlerine_dokunulmaz(admin_client: TestClient) -> None:
    assert _code(admin_client.delete(f"{URL}/long_document")) == (404, "not_found")
    assert _task_types(admin_client) == ["coding", "default", "image", "trial"]


# %00: PostgreSQL bu karakteri yazıda saklayamaz, sorguya ulaşırsa 500 olurdu.
@pytest.mark.parametrize("task_type", ["Coding", "1coding", "uzun-metin", "a%00", "a" * 65])
def test_bicimi_yanlis_gorev_turu_reddedilir(admin_client: TestClient, task_type: str) -> None:
    response = admin_client.delete(f"{URL}/{task_type}")

    assert _code(response) == (422, "validation_failed")
    assert [error["field"] for error in response.json()["errors"]] == ["task_type"]


@pytest.mark.usefixtures("coding")
def test_iki_silme_isteginden_biri_siler(admin_client: TestClient) -> None:
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda _: admin_client.delete(f"{URL}/coding"), range(2)))

    assert sorted(answer.status_code for answer in answers) == [204, 404]
    assert len(_audit_logs(admin_client)) == 1


@pytest.mark.usefixtures("coding")
def test_denetim_kaydi_yazilamazsa_kural_silinmez(
    admin_client: TestClient, empty_database_url: str
) -> None:
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE tbl_audit_logs"))
    engine.dispose()

    with pytest.raises(ProgrammingError):
        admin_client.delete(f"{URL}/coding")

    assert "coding" in _task_types(admin_client)
