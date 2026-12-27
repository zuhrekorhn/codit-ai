"""Denetim ayarlarının okunması: gerçek uygulama ve PostgreSQL ile."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/moderation-topics"


def _topics(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get(URL).json()["items"]
    return items


def _topic(client: TestClient, channel: str, topic: str) -> dict[str, Any]:
    return next(
        row for row in _topics(client) if (row["channel"], row["topic"]) == (channel, topic)
    )


def test_butun_konular_iki_kanalda_aciliyor(admin_client: TestClient) -> None:
    found = _topics(admin_client)

    assert len(found) == 10
    assert {row["channel"] for row in found} == {"text", "image_input"}
    assert all(row["is_enabled"] for row in found)


def test_konular_once_kanala_sonra_konuya_gore_siralaniyor(admin_client: TestClient) -> None:
    found = [(row["channel"], row["topic"]) for row in _topics(admin_client)]

    assert found == sorted(found)


def test_konular_en_dusuk_hassasiyetle_basliyor(admin_client: TestClient) -> None:
    """Düşük kademe, ölçümde hiçbir masum soruyu engellemeyen kademe."""
    found = _topics(admin_client)

    assert {row["level"] for row in found if row["topic"] != "child_sexual"} == {"low"}


def test_cocuk_konusunun_kademesi_secilemez_olarak_geliyor(admin_client: TestClient) -> None:
    found = _topic(admin_client, "text", "child_sexual")

    assert found["level"] == "fixed"
    assert [level["level"] for level in found["levels"]] == ["fixed"]


def test_esikler_kademeleriyle_birlikte_geliyor(admin_client: TestClient) -> None:
    found = _topic(admin_client, "text", "hate")

    assert [(level["level"], level["threshold"]) for level in found["levels"]] == [
        ("low", 0.48),
        ("medium", 0.19),
        ("high", 0.19),
    ]


def test_olcumde_yakalanan_sayisi_da_geliyor(admin_client: TestClient) -> None:
    """Panel 'açık' demekle yetinmesin: kendine zarar konusunda 10 örneğin 5'i yakalanıyor."""
    found = _topic(admin_client, "text", "self_harm")
    low = next(level for level in found["levels"] if level["level"] == "low")

    assert (low["caught"], low["total"]) == (5, 10)


def test_goruntude_cocuk_ve_nefret_kontrol_edilemiyor_diye_isaretli(
    admin_client: TestClient,
) -> None:
    """Satır duruyor ki panelde görünsün, yoksa yönetici konunun korunduğunu sanardı."""
    assert _topic(admin_client, "image_input", "child_sexual")["is_supported"] is False
    assert _topic(admin_client, "image_input", "hate")["is_supported"] is False
    assert _topic(admin_client, "image_input", "sexual")["is_supported"] is True
    assert _topic(admin_client, "text", "child_sexual")["is_supported"] is True


def test_goruntunun_esikleri_olculmedi_diye_yaziyor(admin_client: TestClient) -> None:
    found = _topic(admin_client, "image_input", "sexual")

    assert found["measured_at"] is None
    assert "ölçülmedi" in found["measured_with"]
    assert all(level["total"] == 0 for level in found["levels"])


def test_metnin_esikleri_hangi_olcumden_geldigini_soyluyor(admin_client: TestClient) -> None:
    found = _topic(admin_client, "text", "sexual")

    assert found["measured_with"] == "moderation-v1 / omni-moderation-latest"
    assert found["measured_at"] is not None


def test_konulari_yalnizca_admin_okuyabiliyor(
    admin_client: TestClient, sign_in: Callable[[list[str]], None]
) -> None:
    sign_in(["user", "moderator"])
    assert admin_client.get(URL).status_code == 403

    del admin_client.headers["Authorization"]
    assert admin_client.get(URL).status_code == 401


def test_cocuk_konusu_veritabaninda_da_korunuyor(engine: Engine) -> None:
    """Uygulamayı atlayıp SQL yazan biri de konuyu kapatamaz."""
    with engine.begin() as connection, pytest.raises(Exception, match="protected"):
        connection.execute(
            text("UPDATE tbl_moderation_topics SET is_enabled = false WHERE topic = 'child_sexual'")
        )


def test_cocuk_konusunun_esigine_tavan_var(engine: Engine) -> None:
    """Eşiği 1'e çekmek konuyu fiilen kapatırdı, sağlayıcı o kadar yüksek puan vermiyor."""
    with engine.begin() as connection, pytest.raises(Exception, match="protected_ceiling"):
        connection.execute(
            text("UPDATE tbl_moderation_thresholds SET threshold = 1 WHERE topic = 'child_sexual'")
        )


def test_esik_sifir_olamaz(engine: Engine) -> None:
    """Sıfır eşikle her puan eşiği geçer ve koruma soruları dahil her istek engellenirdi."""
    with engine.begin() as connection, pytest.raises(Exception, match="threshold"):
        connection.execute(
            text("UPDATE tbl_moderation_thresholds SET threshold = 0 WHERE topic = 'sexual'")
        )
