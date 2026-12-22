"""Sistem promptu uçları: gerçek uygulama ve PostgreSQL ile."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/system-prompts"
# Payın tam sınırı: 10 + 980 / 2 = 500 token.
LONGEST = "a" * 980


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def _versions(client: TestClient) -> list[tuple[str, bool]]:
    return [(item["version"], item["is_live"]) for item in client.get(URL).json()["items"]]


def _actions(client: TestClient) -> list[tuple[str, str, Any, Any]]:
    items = client.get("/v1/admin/model/audit-logs").json()["items"]
    return [
        (item["action"], item["target_id"], item["before"], item["after"])
        for item in items
        if item["target_type"] == "system_prompt"
    ]


def _create(client: TestClient, text: str = "Yeni metin.", note: str = "Deneme") -> Any:
    response = client.post(URL, json={"text": text, "note": note})
    assert response.status_code == 201, response.text
    return response.json()


def _publishable(client: TestClient) -> str:
    version: str = _create(client)["version"]
    noted = client.patch(f"{URL}/{version}", json={"eval_note": "160 sorudan 151'i doğru."})
    assert noted.status_code == 200
    return version


def test_ilk_surum_yayinda_ve_paylari_gorunur(admin_client: TestClient) -> None:
    body = admin_client.get(URL).json()

    assert (body["max_tokens"], body["max_search_tokens"]) == (500, 500)
    (first,) = body["items"]
    assert (first["version"], first["is_live"], first["was_live"]) == ("v1", True, True)
    assert first["created_by"] is None
    assert (first["search_text"], first["search_tokens"]) == (None, None)
    assert first["tokens"] == 10 + (len(first["text"].encode()) + 1) // 2


def test_yeni_surum_yayina_girmeden_kaydedilir(
    admin_client: TestClient, admin_id: uuid.UUID
) -> None:
    created = _create(admin_client, text="Bir\r\nİki", note="  Kısa yazsın  ")

    assert created["version"] == "v2"
    assert (created["text"], created["note"]) == ("Bir\nİki", "Kısa yazsın")
    assert (created["is_live"], created["was_live"], created["eval_note"]) == (False, False, None)
    assert created["created_by"] == str(admin_id)
    assert _versions(admin_client) == [("v2", False), ("v1", True)]
    assert _actions(admin_client) == [
        ("system_prompt.created", "v2", None, {"note": "Kısa yazsın"})
    ]


def test_paya_sigmayan_metin_kaydedilmez(admin_client: TestClient) -> None:
    assert _create(admin_client, text=LONGEST)["tokens"] == 500

    response = admin_client.post(URL, json={"text": LONGEST + "a", "note": "n"})

    assert _code(response) == (422, "prompt_too_long")
    assert (response.json()["tokens"], response.json()["max_tokens"]) == (501, 500)
    assert response.json()["field"] == "text"


def test_arama_bolumu_surumle_kaydedilir(admin_client: TestClient) -> None:
    body = {"text": "Metin", "search_text": "Bugün {tarih}.\r\nAra.", "note": "n"}

    created = admin_client.post(URL, json=body).json()

    assert created["search_text"] == "Bugün {tarih}.\nAra."
    assert created["search_tokens"] == 30
    assert admin_client.get(f"{URL}/v2").json() == created
    blank = admin_client.post(URL, json=body | {"search_text": "  "}).json()
    assert (blank["search_text"], blank["search_tokens"]) == (None, None)


def test_gorsel_bolumu_kendi_payiyla_kaydedilir(admin_client: TestClient) -> None:
    body = {"text": "Metin", "image_text": "Resim isterse\r\nçiz.", "note": "n"}

    created = admin_client.post(URL, json=body).json()
    too_long = admin_client.post(URL, json=body | {"image_text": "a" * 1981})

    assert (created["image_text"], created["image_tokens"]) == ("Resim isterse\nçiz.", 20)
    assert admin_client.get(f"{URL}/v2").json() == created
    assert admin_client.get(URL).json()["max_image_tokens"] == 1000
    assert _code(too_long) == (422, "prompt_too_long")
    assert too_long.json()["field"] == "image_text"


def test_paya_sigmayan_arama_bolumu_kaydedilmez(admin_client: TestClient) -> None:
    body = {"text": "Metin", "search_text": LONGEST + "a", "note": "n"}

    response = admin_client.post(URL, json=body)

    assert _code(response) == (422, "prompt_too_long")
    assert response.json()["field"] == "search_text"


@pytest.mark.parametrize(
    ("body", "field"),
    [({"text": " \n ", "note": "n"}, "text"), ({"text": "a", "note": "   "}, "note")],
)
def test_bos_metin_ve_bos_not_reddedilir(
    admin_client: TestClient, body: dict[str, str], field: str
) -> None:
    response = admin_client.post(URL, json=body)

    assert _code(response) == (422, "validation_failed")
    assert [error["field"] for error in response.json()["errors"]] == [field]


def test_notu_olmayan_yeni_surum_yayina_alinamaz(admin_client: TestClient) -> None:
    version = _create(admin_client)["version"]

    assert _code(admin_client.post(f"{URL}/{version}/publish")) == (422, "eval_missing")
    assert _versions(admin_client) == [("v2", False), ("v1", True)]


def test_notu_olan_surum_yayina_girer_ve_eskisine_notsuz_donulur(
    admin_client: TestClient,
) -> None:
    version = _publishable(admin_client)

    published = admin_client.post(f"{URL}/{version}/publish")

    assert published.status_code == 200
    assert (published.json()["is_live"], published.json()["was_live"]) == (True, True)
    assert _versions(admin_client) == [("v2", True), ("v1", False)]
    # v1'in notu yok, ama bir kez yayındaydı. Geri dönmek için not gerekmez.
    assert admin_client.post(f"{URL}/v1/publish").status_code == 200
    assert _versions(admin_client) == [("v2", False), ("v1", True)]
    published_actions = [
        action for action in _actions(admin_client) if action[0] == "system_prompt.published"
    ]
    assert published_actions[:2] == [
        ("system_prompt.published", "v1", {"version": "v2"}, {"version": "v1"}),
        ("system_prompt.published", "v2", {"version": "v1"}, {"version": "v2"}),
    ]


def test_yayindaki_surum_yeniden_yayina_alinamaz(admin_client: TestClient) -> None:
    assert _code(admin_client.post(f"{URL}/v1/publish")) == (409, "already_live")


def test_not_yayina_kadar_degisir_sonra_degismez(admin_client: TestClient) -> None:
    version = _publishable(admin_client)
    changed = admin_client.patch(f"{URL}/{version}", json={"eval_note": "Yeniden çalıştırdım."})
    assert changed.json()["eval_note"] == "Yeniden çalıştırdım."
    assert _actions(admin_client)[0] == (
        "system_prompt.eval_noted",
        version,
        {"eval_note": "160 sorudan 151'i doğru."},
        {"eval_note": "Yeniden çalıştırdım."},
    )
    admin_client.post(f"{URL}/{version}/publish")

    response = admin_client.patch(f"{URL}/{version}", json={"eval_note": "Değiştirdim."})

    assert _code(response) == (409, "eval_locked")


def test_olmayan_surum_404_gecersiz_ad_422_doner(admin_client: TestClient) -> None:
    assert _code(admin_client.get(f"{URL}/v9")) == (404, "not_found")
    assert _code(admin_client.post(f"{URL}/v9/publish")) == (404, "not_found")
    assert admin_client.get(f"{URL}/v0").status_code == 422


def test_admin_olmayan_giremez(admin_client: TestClient, sign_in: Any) -> None:
    sign_in(["user"])

    assert admin_client.get(URL).status_code == 403
    assert admin_client.post(URL, json={"text": "a", "note": "n"}).status_code == 403


def test_ayni_anda_kaydedilen_surumlerin_numarasi_bosluksuz_artar(
    admin_client: TestClient,
) -> None:
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(
                lambda i: (
                    admin_client.post(URL, json={"text": f"Metin {i}", "note": "n"}).status_code
                ),
                range(8),
            )
        )

    assert codes == [201] * 8
    assert [version for version, _ in _versions(admin_client)] == [f"v{n}" for n in range(9, 0, -1)]
