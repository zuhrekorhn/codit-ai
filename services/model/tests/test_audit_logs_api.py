"""GET /v1/admin/model/audit-logs: gerçek uygulama ve PostgreSQL ile.

Yalnızca token'ın imza kontrolü taklit edilir.
"""

import base64
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert

from model_service.adapters.tables import audit_logs

URL = "/v1/admin/model/audit-logs"
ADMIN = uuid.UUID("018f0000-0000-7000-8000-000000000001")
NOON = datetime(2027, 1, 20, 12, 0, tzinfo=UTC)


def _row(number: int, **changes: Any) -> dict[str, Any]:
    """number büyüdükçe kayıt yenileşir."""
    row = {
        "id": uuid.UUID(int=number),
        "occurred_at": NOON + timedelta(minutes=number),
        "actor_type": "user",
        "actor_user_id": ADMIN,
        "actor_roles": ["admin"],
        "action": "model.updated",
        "target_type": "model",
        "target_id": "m-1",
        "before": {"display_name": "Eski"},
        "after": {"display_name": "Yeni"},
        "trace_id": "0" * 31 + "1",
    }
    return row | changes


def _store(url: str, *rows: dict[str, Any]) -> None:
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(insert(audit_logs), list(rows))
    engine.dispose()


def _ids(page: dict[str, Any]) -> list[int]:
    return [uuid.UUID(item["id"]).int for item in page["items"]]


def test_kayit_butun_alanlariyla_doner(admin_client: TestClient, empty_database_url: str) -> None:
    _store(empty_database_url, _row(1))

    response = admin_client.get(URL)

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": "00000000-0000-0000-0000-000000000001",
                "occurred_at": "2027-01-20T12:01:00Z",
                "actor_type": "user",
                "actor_user_id": str(ADMIN),
                "actor_roles": ["admin"],
                "action": "model.updated",
                "target_type": "model",
                "target_id": "m-1",
                "before": {"display_name": "Eski"},
                "after": {"display_name": "Yeni"},
                "trace_id": "00000000000000000000000000000001",
            }
        ],
        "next_cursor": None,
    }


def test_sistemin_yaptigi_islem_bos_alanlarla_doner(
    admin_client: TestClient, empty_database_url: str
) -> None:
    system: dict[str, Any] = {"actor_type": "system", "actor_user_id": None, "actor_roles": []}
    _store(empty_database_url, _row(1, **system, before=None, after=None, trace_id=None))

    (item,) = admin_client.get(URL).json()["items"]

    assert (item["actor_type"], item["actor_user_id"]) == ("system", None)
    assert (item["before"], item["after"], item["trace_id"]) == (None, None, None)


def test_en_yeni_kayit_ustte_ve_sayfalar_cakismaz(
    admin_client: TestClient, empty_database_url: str
) -> None:
    # 2, 3 ve 4 aynı anda yazılmış. Sayfa sınırı aralarına denk gelse de hiçbiri kaybolmaz.
    _store(
        empty_database_url,
        _row(1),
        *(_row(number, occurred_at=NOON + timedelta(minutes=2)) for number in (2, 3, 4)),
        _row(5),
    )

    pages: list[list[int]] = []
    cursor = None
    while not pages or cursor:
        params = {"limit": "2"} | ({} if cursor is None else {"cursor": cursor})
        page = admin_client.get(URL, params=params).json()
        pages.append(_ids(page))
        cursor = page["next_cursor"]

    assert pages == [[5, 4], [3, 2], [1]]


def test_sayfa_tam_dolunca_bos_bir_sayfa_daha_vaat_edilmez(
    admin_client: TestClient, empty_database_url: str
) -> None:
    _store(empty_database_url, _row(1), _row(2))

    assert admin_client.get(URL, params={"limit": 2}).json()["next_cursor"] is None


@pytest.mark.parametrize("roles", [["user"], ["user", "moderator"], []])
def test_admin_olmayan_goremez(
    admin_client: TestClient, sign_in: Callable[[list[str]], None], roles: list[str]
) -> None:
    sign_in(roles)

    response = admin_client.get(URL)

    assert (response.status_code, response.json()["code"]) == (403, "forbidden")


def test_tokensiz_istek_401_alir(admin_client: TestClient) -> None:
    del admin_client.headers["Authorization"]

    assert admin_client.get(URL).status_code == 401


@pytest.mark.parametrize(
    "position",
    [
        "occurred:dün|1",
        "occurred:2027-01-20T12:00:00+00:00",
        f"updated:{NOON}|{ADMIN}",
        # Saat dilimi yok, hangi an olduğu belirsiz.
        f"occurred:2027-01-20T12:00:00|{ADMIN}",
    ],
)
def test_bozuk_imlec_422_alir(admin_client: TestClient, position: str) -> None:
    cursor = base64.urlsafe_b64encode(position.encode()).decode()

    response = admin_client.get(URL, params={"cursor": cursor})

    assert response.status_code == 422
    assert response.json()["errors"] == [{"field": "cursor", "code": "invalid"}]


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_kaydi_degistiren_bir_uc_yok(admin_client: TestClient, method: str) -> None:
    assert admin_client.request(method, URL).status_code == 405
