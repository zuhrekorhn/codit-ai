"""Kör okuma uçları: gerçek uygulama ve PostgreSQL ile."""

import json
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert, select, update

from model_service.adapters.tables import (
    eval_answers,
    eval_reading_choices,
    eval_runs,
    eval_verdicts,
    models,
)

pytestmark = pytest.mark.usefixtures("seeded")
RUNS = "/v1/admin/eval-runs"
URL = "/v1/admin/eval-readings"
NOW = datetime.now(UTC)


def _questions(name: str) -> list[dict[str, Any]]:
    path = Path(__file__).parents[1] / "evals" / name / "questions.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _run(
    client: TestClient,
    engine: Engine,
    mark: str,
    eval_set: str = "tr-tasks-v1",
    review: str | None = None,
) -> str:
    """Bitmiş bir sınav. Cevapların hepsi mark ile başlar, review sorusu puanlanmamıştır."""
    with engine.connect() as connection:
        model_id = str(connection.scalar(select(models.c.id).where(models.c.code == "fake-chat")))
    body = {"eval_set": eval_set, "model_id": model_id, "max_cost": 1000}
    response = client.post(RUNS, json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    run_id: str = response.json()["id"]
    rows = [
        {
            "run_id": run_id,
            "question_id": item["id"],
            "status": "answered",
            "attempts": 1,
            "answer": f"{mark} {item['id']}",
            "outcome": None
            if item["scoring"] == "blind"
            else ("review" if item["id"] == review else "correct"),
            "cost": 0,
            "asked_at": NOW,
            "finished_at": NOW,
        }
        for item in _questions(eval_set)
    ]
    with engine.begin() as connection:
        connection.execute(insert(eval_answers), rows)
        done = {"status": "completed", "finished_at": NOW}
        connection.execute(update(eval_runs).where(eval_runs.c.id == run_id).values(**done))
    return run_id


def _start(client: TestClient, baseline: str, challenger: str) -> httpx2.Response:
    return client.post(URL, json={"baseline_run_id": baseline, "challenger_run_id": challenger})


def _decide(client: TestClient, reading_id: str, item_id: str, decision: str) -> httpx2.Response:
    return client.put(f"{URL}/{reading_id}/decisions/{item_id}", json={"decision": decision})


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def _actions(client: TestClient) -> list[str]:
    items = client.get("/v1/admin/model/audit-logs").json()["items"]
    return [item["action"] for item in items if item["target_type"] == "eval_reading"]


def test_okuma_hangi_cevabin_kimin_oldugunu_soylemez(
    admin_client: TestClient, engine: Engine
) -> None:
    first, second = (_run(admin_client, engine, mark) for mark in ("eski", "yeni"))

    response = _start(admin_client, first, second)

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"id", "eval_set", "created_at", "finished_at", "compared_runs", "items"}
    assert first not in response.text
    assert second not in response.text
    assert body["compared_runs"] is None
    items = body["items"]
    assert len(items) == 60
    assert {item["decision"] for item in items} == {None}
    # Aday bazen solda bazen sağdadır, ama aynı soruda hep aynı yerde.
    assert {item["left"].split()[0] for item in items} == {"eski", "yeni"}
    assert admin_client.get(f"{URL}/{body['id']}").json() == body


def test_karar_dogru_sinava_yazilir_ve_bitene_kadar_degisir(
    admin_client: TestClient, engine: Engine
) -> None:
    first, second = (_run(admin_client, engine, mark) for mark in ("eski", "yeni"))
    reading = _start(admin_client, first, second).json()
    reading_id, items = reading["id"], reading["items"]
    unfinished = admin_client.post(f"{URL}/{reading_id}/finish")
    assert _code(unfinished) == (409, "eval_reading_unfinished")

    assert _decide(admin_client, reading_id, items[0]["id"], "equal").status_code == 204
    for item in items:
        side = "left" if item["left"].startswith("yeni") else "right"
        assert _decide(admin_client, reading_id, item["id"], side).status_code == 204
    # Kaldığı yerden sürerken kararlar okuyanın gördüğü tarafla geri gelir.
    again = _start(admin_client, first, second).json()
    assert again["id"] == reading_id
    for item in again["items"]:
        assert item[item["decision"]].startswith("yeni")

    done = admin_client.post(f"{URL}/{reading_id}/finish")

    assert done.json()["finished_at"] is not None
    with engine.connect() as connection:
        choices = connection.scalars(select(eval_reading_choices.c.choice)).all()
    assert (len(choices), set(choices)) == (60, {"challenger"})
    late = _decide(admin_client, reading_id, items[0]["id"], "equal")
    assert _code(late) == (409, "eval_reading_finished")
    assert admin_client.post(f"{URL}/{reading_id}/finish").json() == done.json()
    assert _actions(admin_client) == ["eval_reading.finished", "eval_reading.started"]


def _compare(client: TestClient, baseline: str, challenger: str) -> httpx2.Response:
    params = {"baseline_run_id": baseline, "challenger_run_id": challenger}
    return client.get("/v1/admin/eval-comparisons", params=params)


def test_okuma_bitene_kadar_ara_sonuc_ve_kazanan_gorunmez(
    admin_client: TestClient, engine: Engine
) -> None:
    first, second = (_run(admin_client, engine, mark) for mark in ("eski", "yeni"))
    before = _compare(admin_client, first, second).json()
    reading = _start(admin_client, first, second).json()
    # Aday 36, bugünkü seçenek 24 soruda seçilir. Fark 12, bu setin kuralı ise 13 istiyor.
    for index, item in enumerate(reading["items"]):
        wanted = "yeni" if index < 36 else "eski"
        side = "left" if item["left"].startswith(wanted) else "right"
        _decide(admin_client, reading["id"], item["id"], side)
    during = _compare(admin_client, first, second).json()
    finished = admin_client.post(f"{URL}/{reading['id']}/finish").json()
    after = _compare(admin_client, first, second).json()

    assert (before["reading"], before["blockers"]) == (None, ["unread"])
    progress = during["reading"]
    assert (progress["item_count"], progress["decided_count"], progress["votes"]) == (60, 60, None)
    assert (during["blockers"], during["winner"]) == (["unread"], None)
    assert after["reading"]["votes"] == {"baseline": 24, "challenger": 36, "equal": 0}
    assert (after["read_margin"], after["blockers"], after["winner"]) == (13, [], "baseline")
    assert finished["compared_runs"] == {"baseline_run_id": first, "challenger_run_id": second}


def test_elle_puan_okuma_bitince_sonuca_girer(admin_client: TestClient, engine: Engine) -> None:
    fact = next(item for item in _questions("tr-general-v1") if item["scoring"] == "fact")
    first = _run(admin_client, engine, "eski", "tr-general-v1")
    second = _run(admin_client, engine, "yeni", "tr-general-v1", review=fact["id"])
    reading = _start(admin_client, first, second).json()
    for item in reading["items"]:
        decision = "wrong" if item["kind"] == "fact" else "equal"
        _decide(admin_client, reading["id"], item["id"], decision)
    during = _compare(admin_client, first, second).json()
    admin_client.post(f"{URL}/{reading['id']}/finish")
    after = _compare(admin_client, first, second).json()

    counts = ("correct", "invented", "review")
    assert [during["challenger"][name] for name in counts] == [159, 0, 1]
    assert during["blockers"] == ["unread", "review"]
    assert [after["challenger"][name] for name in counts] == [159, 1, 0]
    assert (after["baseline"]["correct"], after["winner"]) == (160, "baseline")


def test_puanda_acik_ara_onde_olan_aday_kazanir(admin_client: TestClient, engine: Engine) -> None:
    first = _run(admin_client, engine, "eski", "tr-general-v1")
    second = _run(admin_client, engine, "yeni", "tr-general-v1")
    numbers = [item["id"] for item in _questions("tr-general-v1") if item["scoring"] == "number"]
    is_first = eval_answers.c.run_id == first
    with engine.begin() as connection:
        ids = eval_answers.c.question_id.in_(numbers[:11])
        connection.execute(update(eval_answers).where(is_first, ids).values(outcome="wrong"))
    reading = _start(admin_client, first, second).json()
    for item in reading["items"]:
        _decide(admin_client, reading["id"], item["id"], "equal")
    admin_client.post(f"{URL}/{reading['id']}/finish")

    assert _compare(admin_client, first, second).json()["winner"] == "challenger"
    assert _code(_compare(admin_client, second, first)) == (409, "eval_reading_reversed")


def test_yarim_sinavda_karar_yoktur_farkli_setler_karsilastirilmaz(
    admin_client: TestClient, engine: Engine
) -> None:
    first, second = (_run(admin_client, engine, mark) for mark in ("eski", "yeni"))
    general = _run(admin_client, engine, "genel", "tr-general-v1")
    with engine.begin() as connection:
        connection.execute(
            update(eval_runs).where(eval_runs.c.id == second).values(status="budget_reached")
        )

    half = _compare(admin_client, first, second).json()
    assert (half["blockers"], half["winner"]) == (["incomplete", "unread"], None)
    assert _code(_compare(admin_client, first, general)) == (422, "validation_failed")
    assert _code(_compare(admin_client, first, first)) == (422, "validation_failed")


def test_kuralin_kararsiz_kaldigi_cevap_bir_kez_puanlanir(
    admin_client: TestClient, engine: Engine
) -> None:
    fact = next(item for item in _questions("tr-general-v1") if item["scoring"] == "fact")
    first = _run(admin_client, engine, "eski", "tr-general-v1")
    second = _run(admin_client, engine, "yeni", "tr-general-v1", review=fact["id"])
    reading = _start(admin_client, first, second).json()
    item = next(item for item in reading["items"] if item["kind"] == "fact")

    assert (item["left"], item["right"]) == (f"yeni {fact['id']}", None)
    assert item["expected"] == fact["answers"]
    wrong_kind = _decide(admin_client, reading["id"], item["id"], "left")
    assert _code(wrong_kind) == (422, "validation_failed")
    assert _decide(admin_client, reading["id"], item["id"], "wrong").status_code == 204
    assert _decide(admin_client, reading["id"], item["id"], "correct").status_code == 204

    with engine.connect() as connection:
        verdict = connection.execute(select(eval_verdicts)).one()
        outcome = connection.scalar(
            select(eval_answers.c.outcome).where(
                eval_answers.c.run_id == second, eval_answers.c.question_id == fact["id"]
            )
        )
    assert (str(verdict.run_id), verdict.verdict) == (second, "correct")
    # Kuralın kendi kararı değişmez.
    assert outcome == "review"
    third = _run(admin_client, engine, "baska", "tr-general-v1")
    other = _start(admin_client, third, second).json()
    assert {item["kind"] for item in other["items"]} == {"pair"}


def test_ayni_iki_sinav_bir_kez_okunur(admin_client: TestClient, engine: Engine) -> None:
    first, second = (_run(admin_client, engine, mark) for mark in ("eski", "yeni"))
    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(lambda _: _start(admin_client, first, second), range(2)))

    assert both[0].json()["id"] == both[1].json()["id"]
    assert _actions(admin_client) == ["eval_reading.started"]
    assert _code(_start(admin_client, second, first)) == (409, "eval_reading_reversed")


def test_karar_cikmayacak_sinavlar_okunmaz(admin_client: TestClient, engine: Engine) -> None:
    first, second = (_run(admin_client, engine, mark) for mark in ("eski", "yeni"))
    general = _run(admin_client, engine, "genel", "tr-general-v1")
    invalid = (422, "validation_failed")
    assert _code(_start(admin_client, first, first)) == invalid
    assert _code(_start(admin_client, first, general)) == invalid
    assert _code(_start(admin_client, first, str(uuid.uuid4()))) == invalid
    is_second = eval_answers.c.run_id == second
    with engine.begin() as connection:
        failed = {"status": "failed", "answer": None, "error_code": "timeout"}
        one = eval_answers.c.question_id == _questions("tr-tasks-v1")[0]["id"]
        connection.execute(update(eval_answers).where(is_second, one).values(**failed))

    assert _code(_start(admin_client, first, second)) == (409, "eval_run_incomplete")


def test_seti_degisen_okuma_acilmaz(admin_client: TestClient, engine: Engine) -> None:
    first, second = (_run(admin_client, engine, mark) for mark in ("eski", "yeni"))
    reading_id = _start(admin_client, first, second).json()["id"]
    with engine.begin() as connection:
        connection.execute(
            update(eval_runs).where(eval_runs.c.id == second).values(set_digest="0" * 64)
        )

    assert _code(admin_client.get(f"{URL}/{reading_id}")) == (409, "eval_set_changed")
    assert _code(_start(admin_client, first, second)) == (409, "eval_set_changed")


def test_olmayan_okuma_ve_cevap_404_doner(admin_client: TestClient, engine: Engine) -> None:
    missing = f"{URL}/{uuid.uuid4()}"
    assert admin_client.get(missing).status_code == 404
    assert admin_client.post(f"{missing}/finish").status_code == 404
    first, second = (_run(admin_client, engine, mark) for mark in ("eski", "yeni"))
    reading_id = _start(admin_client, first, second).json()["id"]
    assert _decide(admin_client, reading_id, "pair:yok", "left").status_code == 404


def test_admin_olmayan_okuyamaz(
    admin_client: TestClient, sign_in: Callable[[list[str]], None]
) -> None:
    sign_in(["user"])
    assert admin_client.get(f"{URL}/{uuid.uuid4()}").status_code == 403
