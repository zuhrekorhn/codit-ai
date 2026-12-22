"""Soru seti uçları: gerçek uygulama ve PostgreSQL ile. Soruları bu uçlar sormaz, worker sorar."""

import json
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert, select, update

from model_service.adapters.tables import eval_answers, eval_runs, model_prices, models
from model_service.config import ModelApiSettings
from model_service.domain.eval_run import month_start

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/eval-runs"
DOLLAR = 100_000_000


@pytest.fixture
def settings(settings: ModelApiSettings) -> ModelApiSettings:
    return settings.model_copy(
        update={"eval_run_limit": 2 * DOLLAR, "eval_monthly_limit": 3 * DOLLAR}
    )


def _model(engine: Engine, code: str = "fake-chat") -> str:
    with engine.connect() as connection:
        return str(connection.scalar(select(models.c.id).where(models.c.code == code)))


def _make_real(engine: Engine) -> None:
    """fake-chat'i gerçek bir sağlayıcının modeli yapar, harcaması aylık sınıra girsin diye."""
    with engine.begin() as connection:
        connection.execute(update(models).values(provider="openai"))


def _start(
    client: TestClient, engine: Engine, *, key: str | None = None, **changes: Any
) -> httpx2.Response:
    body = {"eval_set": "tr-tasks-v1", "model_id": _model(engine), "max_cost": DOLLAR, **changes}
    return client.post(URL, json=body, headers={"Idempotency-Key": key or str(uuid.uuid4())})


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def _field(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["errors"][0]["field"]


def _answer(engine: Engine, run_id: str, question_id: str, **changes: Any) -> None:
    values = {
        "run_id": run_id,
        "question_id": question_id,
        "status": "answered",
        "attempts": 1,
        "answer": "Cevap",
        "cost": 1000,
        "asked_at": datetime.now(UTC),
        "finished_at": datetime.now(UTC),
        **changes,
    }
    with engine.begin() as connection:
        connection.execute(insert(eval_answers).values(**values))


def _questions(name: str) -> list[dict[str, Any]]:
    path = Path(__file__).parents[1] / "evals" / name / "questions.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _actions(client: TestClient) -> list[str]:
    items = client.get("/v1/admin/model/audit-logs").json()["items"]
    return [item["action"] for item in items if item["target_type"] == "eval_run"]


def test_setler_ve_harcama_sinirlari_gorunur(admin_client: TestClient) -> None:
    body = admin_client.get("/v1/admin/eval-sets").json()

    sets = {item["name"]: item for item in body["items"]}
    assert (sets["tr-general-v1"]["question_count"], sets["tr-general-v1"]["blind_count"]) == (
        200,
        40,
    )
    assert sets["tr-tasks-v1"]["task_types"] == ["coding", "summarization", "translation"]
    assert body["budget"] == {
        "spent_this_month": 0,
        "reserved": 0,
        "monthly_limit": 3 * DOLLAR,
        "run_limit": 2 * DOLLAR,
    }


def test_sinav_o_anki_kosullariyla_siraya_girer(
    admin_client: TestClient, engine: Engine, admin_id: uuid.UUID
) -> None:
    with engine.begin() as connection:
        connection.execute(
            update(models).where(models.c.code == "fake-chat").values(reasoning_effort="low")
        )

    response = _start(admin_client, engine)

    assert response.status_code == 201, response.text
    run = response.json()
    assert (run["status"], run["question_count"], run["cost"]) == ("queued", 60, 0)
    assert (run["reasoning_effort"], run["system_prompt_version"]) == ("low", "v1")
    assert run["created_by"] == str(admin_id)
    assert set(run["counts"].values()) == {0}
    assert admin_client.get(f"{URL}/{run['id']}").json() == run
    assert _actions(admin_client) == ["eval_run.started"]
    with engine.connect() as connection:
        row = connection.execute(select(eval_runs)).one()
    assert row.gateway_model_name
    assert len(row.set_digest) == 64


def test_null_dusunme_ayari_katalogdakinin_yerine_gecer(
    admin_client: TestClient, engine: Engine
) -> None:
    with engine.begin() as connection:
        fake_chat = models.c.code == "fake-chat"
        connection.execute(update(models).where(fake_chat).values(reasoning_effort="low"))

    run = _start(admin_client, engine, reasoning_effort=None).json()

    assert run["reasoning_effort"] is None


def test_ayni_istek_ikinci_sinav_baslatmaz(admin_client: TestClient, engine: Engine) -> None:
    key = str(uuid.uuid4())
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda _: _start(admin_client, engine, key=key), range(2))

    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert _actions(admin_client) == ["eval_run.started"]
    changed = _start(admin_client, engine, key=key, reasoning_effort=None)
    assert _code(changed) == (422, "idempotency_key_reused")


def test_gecersiz_istek_alaniyla_reddedilir(admin_client: TestClient, engine: Engine) -> None:
    assert _field(_start(admin_client, engine, eval_set="../prompts")) == (422, "eval_set")
    assert _field(_start(admin_client, engine, model_id=str(uuid.uuid4()))) == (422, "model_id")
    assert _field(_start(admin_client, engine, system_prompt_version="v9")) == (
        422,
        "system_prompt_version",
    )
    assert _field(_start(admin_client, engine, max_cost=2 * DOLLAR + 1)) == (422, "max_cost")
    image = _start(admin_client, engine, model_id=_model(engine, "fake-image"))
    assert _code(image) == (422, "kind_mismatch")
    assert admin_client.get(URL).json() == {"items": [], "next_cursor": None}


def test_aylik_sinir_suren_sinavlarin_payini_da_sayar(
    admin_client: TestClient, engine: Engine
) -> None:
    _make_real(engine)
    run = _start(admin_client, engine, max_cost=2 * DOLLAR).json()
    _answer(engine, run["id"], "code-1", cost=DOLLAR // 2)

    budget = admin_client.get("/v1/admin/eval-sets").json()["budget"]
    assert (budget["spent_this_month"], budget["reserved"]) == (DOLLAR // 2, DOLLAR * 3 // 2)
    assert _code(_start(admin_client, engine, max_cost=DOLLAR + 1)) == (
        422,
        "eval_budget_exceeded",
    )
    assert _start(admin_client, engine, max_cost=DOLLAR).status_code == 201


def test_sahte_modelin_sinavi_aylik_sinirdan_dusmez(
    admin_client: TestClient, engine: Engine
) -> None:
    run = _start(admin_client, engine, max_cost=2 * DOLLAR).json()
    _answer(engine, run["id"], "code-1", cost=DOLLAR // 2)

    budget = admin_client.get("/v1/admin/eval-sets").json()["budget"]
    assert (budget["spent_this_month"], budget["reserved"]) == (0, 0)
    assert _start(admin_client, engine, max_cost=2 * DOLLAR).status_code == 201


def test_gecen_ayin_harcamasi_bu_aya_sayilmaz(admin_client: TestClient, engine: Engine) -> None:
    _make_real(engine)
    run = _start(admin_client, engine).json()
    before = month_start(datetime.now(UTC)) - timedelta(seconds=1)
    _answer(engine, run["id"], "code-1", asked_at=before)

    assert admin_client.get("/v1/admin/eval-sets").json()["budget"]["spent_this_month"] == 0


def test_ay_turkiye_saatiyle_baslar() -> None:
    assert month_start(datetime(2026, 12, 31, 21, 30, tzinfo=UTC)).month == 1


def test_iptal_kalan_payi_serbest_birakir_ve_bir_kez_yazilir(
    admin_client: TestClient, engine: Engine
) -> None:
    _make_real(engine)
    run = _start(admin_client, engine).json()

    cancelled = admin_client.post(f"{URL}/{run['id']}/cancel")
    again = admin_client.post(f"{URL}/{run['id']}/cancel")

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["finished_at"] is not None
    assert again.json() == cancelled.json()
    assert admin_client.get("/v1/admin/eval-sets").json()["budget"]["reserved"] == 0
    assert sorted(_actions(admin_client)) == ["eval_run.cancelled", "eval_run.started"]


def test_cevaplar_set_sirasiyla_ve_sayilariyla_gelir(
    admin_client: TestClient, engine: Engine
) -> None:
    run_id = _start(admin_client, engine, eval_set="tr-general-v1").json()["id"]
    everything = admin_client.get("/v1/admin/eval-sets").json()["items"]
    assert everything
    _answer(engine, run_id, "own-2")
    _answer(engine, run_id, "own-1", status="failed", answer=None, error_code="timeout")
    _answer(engine, run_id, "own-3", status="asking", answer=None, finished_at=None)

    items = admin_client.get(f"{URL}/{run_id}/answers").json()["items"]
    counts = admin_client.get(f"{URL}/{run_id}").json()["counts"]

    assert [item["question_id"] for item in items] == ["own-1", "own-2", "own-3"]
    assert items[0]["error_code"] == "timeout"
    assert items[1]["prompt"].startswith("Siparişim 10 gündür")
    assert (items[1]["scoring"], items[1]["expected"], items[1]["outcome"]) == ("blind", [], None)
    assert (counts["asking"], counts["blind"], counts["failed"]) == (1, 1, 1)


def test_ozet_uydurulan_cevabi_ve_ortanca_sureyi_ayirir(
    admin_client: TestClient, engine: Engine
) -> None:
    run_id = _start(admin_client, engine, eval_set="tr-general-v1").json()["id"]
    before = admin_client.get(f"{URL}/{run_id}").json()
    questions = {item["scoring"]: item["id"] for item in _questions("tr-general-v1")}
    _answer(engine, run_id, questions["fact"], outcome="wrong", first_text_ms=900)
    _answer(engine, run_id, questions["number"], outcome="wrong", first_text_ms=300)
    _answer(engine, run_id, questions["choice"], outcome="correct", first_text_ms=500)

    run = admin_client.get(f"{URL}/{run_id}").json()

    assert (before["scored"], before["median_first_text_ms"]) == (
        {"question_count": 160, "invented": 0},
        None,
    )
    assert run["counts"]["wrong"] == 2
    assert run["scored"] == {"question_count": 160, "invented": 1}
    assert run["median_first_text_ms"] == 500


def test_seti_degisen_sinavin_cevaplari_yanlis_soruyla_gorunmez(
    admin_client: TestClient, engine: Engine
) -> None:
    run_id = _start(admin_client, engine).json()["id"]
    _answer(engine, run_id, "code-1")
    with engine.begin() as connection:
        connection.execute(update(eval_runs).values(set_digest="0" * 64))

    assert _code(admin_client.get(f"{URL}/{run_id}/answers")) == (409, "eval_set_changed")
    run = admin_client.get(f"{URL}/{run_id}").json()
    assert run["scored"] is None
    assert run["counts"]["blind"] == 1


def _estimate(client: TestClient, engine: Engine, **changes: Any) -> httpx2.Response:
    body = {"eval_set": "tr-tasks-v1", "model_id": _model(engine), **changes}
    return client.post(f"{URL}/estimate", json=body)


def test_onceki_sinav_yoksa_tahmin_kabadir_ve_dusunmeyle_artar(
    admin_client: TestClient, engine: Engine
) -> None:
    low = _estimate(admin_client, engine, reasoning_effort="low").json()
    medium = _estimate(admin_client, engine, reasoning_effort="medium").json()

    assert (low["basis"], medium["basis"]) == ("rough", "rough")
    assert 0 < low["estimated_cost"] < medium["estimated_cost"]
    assert low["suggested_max_cost"] > 2 * low["estimated_cost"]
    assert admin_client.get(URL).json()["items"] == []


def test_tahmin_onceki_sinavin_tokenini_bugunku_fiyatla_carpar(
    admin_client: TestClient, engine: Engine
) -> None:
    run_id = _start(admin_client, engine, reasoning_effort="low").json()["id"]
    questions = _questions("tr-tasks-v1")
    # Cevapların tutarı bilerek yanlış, tahmin eski tutarı değil token sayısını kullanmalı.
    tokens = {"input_tokens": 1_000_000, "output_tokens": 0, "cost": 7}
    _answer(engine, run_id, questions[0]["id"], **tokens)
    _answer(engine, run_id, questions[1]["id"], input_tokens=None, output_tokens=None)
    assert _estimate(admin_client, engine, reasoning_effort="low").json()["basis"] == "rough"
    with engine.begin() as connection:
        done = {"status": "completed", "finished_at": datetime.now(UTC)}
        connection.execute(update(eval_runs).values(**done))
        price = connection.scalar(
            select(model_prices.c.input_per_mtok).join(
                eval_runs, eval_runs.c.price_id == model_prices.c.id
            )
        )

    found = _estimate(admin_client, engine, reasoning_effort="low").json()

    assert price
    assert (found["basis"], found["estimated_cost"]) == ("previous_run", price * len(questions))
    other = _estimate(admin_client, engine, reasoning_effort=None).json()
    assert other["basis"] == "rough"


def test_tahminde_gecersiz_alan_reddedilir(admin_client: TestClient, engine: Engine) -> None:
    assert _field(_estimate(admin_client, engine, eval_set="yok")) == (422, "eval_set")
    assert _field(_estimate(admin_client, engine, model_id=str(uuid.uuid4()))) == (422, "model_id")


def test_liste_yeniden_eskiye_sayfalanir(admin_client: TestClient, engine: Engine) -> None:
    ids = [_start(admin_client, engine, max_cost=1).json()["id"] for _ in range(3)]

    first = admin_client.get(URL, params={"limit": 2}).json()
    second = admin_client.get(URL, params={"limit": 2, "cursor": first["next_cursor"]}).json()

    assert [run["id"] for run in first["items"] + second["items"]] == ids[::-1]
    assert second["next_cursor"] is None
    assert admin_client.get(URL, params={"cursor": "bozuk"}).status_code == 422


def test_olmayan_sinav_404_doner(admin_client: TestClient) -> None:
    missing = f"{URL}/{uuid.uuid4()}"

    assert admin_client.get(missing).status_code == 404
    assert admin_client.get(f"{missing}/answers").status_code == 404
    assert admin_client.post(f"{missing}/cancel").status_code == 404


def test_admin_olmayan_giremez(
    admin_client: TestClient, sign_in: Callable[[list[str]], None]
) -> None:
    sign_in(["user"])

    assert admin_client.get(URL).status_code == 403
    assert admin_client.get("/v1/admin/eval-sets").status_code == 403


def test_model_acilmadan_once_sinava_girebilir(admin_client: TestClient, engine: Engine) -> None:
    with engine.begin() as connection:
        fake_chat = models.c.code == "fake-chat"
        connection.execute(update(models).where(fake_chat).values(status="test"))

    assert _start(admin_client, engine).status_code == 201
