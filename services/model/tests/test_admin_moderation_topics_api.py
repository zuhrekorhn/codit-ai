"""Denetim ayarlarının okunması ve değiştirilmesi: gerçek uygulama ve PostgreSQL ile."""

from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/moderation-topics"


def _code(answer: httpx2.Response) -> tuple[int, str]:
    return answer.status_code, answer.json()["code"]


def _audit_logs(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get("/v1/admin/model/audit-logs").json()["items"]
    return items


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


def test_konu_kapatilabiliyor(admin_client: TestClient) -> None:
    answer = admin_client.patch(f"{URL}/text/hate", json={"is_enabled": False})

    assert answer.status_code == 200
    assert answer.json()["is_enabled"] is False
    assert _topic(admin_client, "text", "hate")["is_enabled"] is False


def test_hassasiyet_degistirilebiliyor(admin_client: TestClient) -> None:
    answer = admin_client.patch(f"{URL}/text/hate", json={"level": "high"})

    assert answer.status_code == 200
    assert answer.json()["level"] == "high"


def test_yalnizca_gonderilen_alan_degisiyor(admin_client: TestClient) -> None:
    admin_client.patch(f"{URL}/text/hate", json={"level": "medium"})

    answer = admin_client.patch(f"{URL}/text/hate", json={"is_enabled": False})

    assert (answer.json()["level"], answer.json()["is_enabled"]) == ("medium", False)


def test_bos_govde_hicbir_seyi_degistirmiyor(admin_client: TestClient) -> None:
    before = _topic(admin_client, "text", "hate")

    answer = admin_client.patch(f"{URL}/text/hate", json={})

    assert answer.status_code == 200
    assert answer.json()["updated_at"] == before["updated_at"]


def test_degisiklik_islem_gecmisine_yaziliyor(admin_client: TestClient) -> None:
    admin_client.patch(f"{URL}/text/hate", json={"is_enabled": False, "level": "high"})

    logs = _audit_logs(admin_client)

    assert logs[0]["action"] == "moderation_topic.updated"
    assert logs[0]["target_id"] == "text/hate"
    assert logs[0]["before"] == {"is_enabled": True, "level": "low"}
    assert logs[0]["after"] == {"is_enabled": False, "level": "high"}


def test_ayni_istek_ikinci_kez_gelince_kayda_yazilmiyor(admin_client: TestClient) -> None:
    admin_client.patch(f"{URL}/text/hate", json={"level": "high"})
    before = len(_audit_logs(admin_client))

    admin_client.patch(f"{URL}/text/hate", json={"level": "high"})

    assert len(_audit_logs(admin_client)) == before


def test_cocuk_konusu_kapatilamiyor(admin_client: TestClient) -> None:
    answer = admin_client.patch(f"{URL}/text/child_sexual", json={"is_enabled": False})

    assert _code(answer) == (422, "topic_protected")
    assert _topic(admin_client, "text", "child_sexual")["is_enabled"] is True


def test_cocuk_konusunun_hassasiyeti_secilemiyor(admin_client: TestClient) -> None:
    answer = admin_client.patch(f"{URL}/text/child_sexual", json={"level": "high"})

    assert _code(answer) == (422, "topic_protected")
    assert _topic(admin_client, "text", "child_sexual")["level"] == "fixed"


def test_cocuk_konusunu_acik_birakan_istek_kabul_ediliyor(admin_client: TestClient) -> None:
    """Zaten açık olan konuyu yeniden açmak bir şeyi değiştirmiyor, hata saymaya gerek yok."""
    answer = admin_client.patch(f"{URL}/text/child_sexual", json={"is_enabled": True})

    assert answer.status_code == 200
    assert answer.json()["level"] == "fixed"


def test_sabit_kademe_disaridan_secilemiyor(admin_client: TestClient) -> None:
    answer = admin_client.patch(f"{URL}/text/hate", json={"level": "fixed"})

    assert answer.status_code == 422


def test_olmayan_kanal_ve_konu_reddediliyor(admin_client: TestClient) -> None:
    assert admin_client.patch(f"{URL}/ses/hate", json={"level": "high"}).status_code == 422
    assert admin_client.patch(f"{URL}/text/siyaset", json={"level": "high"}).status_code == 422


def test_esik_bu_uctan_degistirilemiyor(admin_client: TestClient) -> None:
    """Eşiği ölçüm belirliyor. Gönderilen alan sessizce yok sayılıyor, satır değişmiyor."""
    admin_client.patch(f"{URL}/text/hate", json={"threshold": 0.9})

    found = _topic(admin_client, "text", "hate")
    low = next(level for level in found["levels"] if level["level"] == "low")

    assert low["threshold"] == 0.48


def test_konulari_yalnizca_admin_degistirebiliyor(
    admin_client: TestClient, sign_in: Callable[[list[str]], None]
) -> None:
    sign_in(["user", "moderator"])
    assert admin_client.patch(f"{URL}/text/hate", json={"level": "high"}).status_code == 403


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
