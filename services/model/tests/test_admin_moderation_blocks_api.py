"""Engellenen isteklerin listesi: gerçek uygulama ve PostgreSQL ile."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from codit_platform.cursors import to_cursor
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert

from model_service.adapters.tables import moderation_blocks

URL = "/v1/admin/moderation-blocks"
NOON = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)

type Block = Callable[..., None]


@pytest.fixture
def block(engine: Engine, admin_client: TestClient) -> Block:
    """Tabloya bir engel satırı yazar. Tabloları admin_client'ın uygulaması açar."""

    def write(**changes: Any) -> None:
        row = {
            "channel": "text",
            "topic": "hate",
            "level": "low",
            "score": 0.512,
            "threshold": 0.48,
            "provider_version": "omni-moderation-latest",
            "blocked_at": NOON,
        }
        with engine.begin() as connection:
            connection.execute(insert(moderation_blocks).values(**(row | changes)))

    return write


def _items(client: TestClient, **query: Any) -> list[dict[str, Any]]:
    answer = client.get(URL, params=query)
    assert answer.status_code == 200, answer.text
    items: list[dict[str, Any]] = answer.json()["items"]
    return items


def test_satirda_puan_ve_o_anki_esik_geliyor(admin_client: TestClient, block: Block) -> None:
    block()

    found = _items(admin_client)[0]

    assert isinstance(found.pop("id"), int)
    assert datetime.fromisoformat(found.pop("blocked_at")) == NOON
    # Kişi, çalışma alanı ve metin hiçbir zaman gelmez.
    assert found == {
        "channel": "text",
        "topic": "hate",
        "level": "low",
        "score": 0.512,
        "threshold": 0.48,
        "provider_version": "omni-moderation-latest",
    }


def test_kayit_yoksa_liste_bos(admin_client: TestClient) -> None:
    assert admin_client.get(URL).json() == {"items": [], "next_cursor": None}


def test_en_yeni_ustte(admin_client: TestClient, block: Block) -> None:
    block(topic="hate", blocked_at=NOON)
    block(topic="sexual", blocked_at=NOON + timedelta(minutes=1))

    assert [row["topic"] for row in _items(admin_client)] == ["sexual", "hate"]


def test_kanala_ve_konuya_gore_suzuluyor(admin_client: TestClient, block: Block) -> None:
    block(channel="text", topic="hate")
    block(channel="text", topic="sexual")
    block(channel="image_input", topic="sexual")

    assert len(_items(admin_client, channel="text")) == 2
    assert len(_items(admin_client, topic="sexual")) == 2
    both = _items(admin_client, channel="image_input", topic="sexual")
    assert [(row["channel"], row["topic"]) for row in both] == [("image_input", "sexual")]


def test_gunler_istanbul_saatine_gore(admin_client: TestClient, block: Block) -> None:
    # İstanbul'da 28 Aralık 00.30, UTC'de hâlâ 27 Aralık.
    block(blocked_at=datetime(2026, 12, 27, 21, 30, tzinfo=UTC))

    assert len(_items(admin_client, **{"from": "2026-12-28", "to": "2026-12-28"})) == 1
    assert _items(admin_client, to="2026-12-27") == []


def test_ayni_anda_yazilanlar_sayfalar_arasinda_kaybolmuyor(
    admin_client: TestClient, block: Block
) -> None:
    for _ in range(5):
        block(topic="hate")
    block(topic="sexual")

    seen: list[int] = []
    query: dict[str, Any] = {"limit": 2, "topic": "hate"}
    for _ in range(3):
        page = admin_client.get(URL, params=query).json()
        seen += [row["id"] for row in page["items"]]
        query["cursor"] = page["next_cursor"]

    assert query["cursor"] is None
    assert len(set(seen)) == len(seen) == 5


@pytest.mark.parametrize(
    "query",
    [
        {"channel": "ses"},
        {"topic": "siyaset"},
        {"from": "2026-12-28", "to": "2026-12-27"},
        {"limit": 101},
        {"cursor": "bozuk"},
        # Başka bir listenin imleci, saat dilimi olmayan zaman ve sığmayan kimlik.
        {"cursor": to_cursor("occurred", f"{NOON.isoformat()}|1")},
        {"cursor": to_cursor("blocked", "2026-12-28T09:00:00|1")},
        {"cursor": to_cursor("blocked", f"{NOON.isoformat()}|{2**63}")},
    ],
)
def test_gecersiz_istek_reddediliyor(admin_client: TestClient, query: dict[str, Any]) -> None:
    answer = admin_client.get(URL, params=query)

    assert (answer.status_code, answer.json()["code"]) == (422, "validation_failed")


def test_yalnizca_admin_okuyabiliyor(
    admin_client: TestClient, sign_in: Callable[[list[str]], None]
) -> None:
    sign_in(["user", "moderator"])
    assert admin_client.get(URL).status_code == 403

    del admin_client.headers["Authorization"]
    assert admin_client.get(URL).status_code == 401
