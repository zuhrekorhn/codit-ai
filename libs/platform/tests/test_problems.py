"""Ortak hata biçimi (Problem Details, RFC 9457).

Beklenen biçim contracts/openapi/common.yaml'daki Problem şemasından okunur.
"""

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from codit_platform.http_client import ServiceUnavailableError
from codit_platform.problems import ProblemError, add_problem_handlers
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from pydantic import BaseModel, Field

COMMON = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "common.yaml"
TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = {"traceparent": f"00-{TRACE_ID}-00f067aa0ba902b7-01"}


class Part(BaseModel):
    text: str = Field(max_length=5)


class Body(BaseModel):
    title: str
    parts: list[Part]


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = FastAPI()
    add_problem_handlers(app)

    @app.get("/credit")
    def credit() -> None:
        raise ProblemError(402, "insufficient_credit", detail="Available credit is 12.")

    @app.get("/in-progress")
    def in_progress() -> None:
        raise ProblemError(
            409,
            "answer_in_progress",
            extra={"message_id": "m-1"},
            headers={"Retry-After": "2"},
        )

    @app.post("/items")
    def items(body: Body) -> None: ...

    @app.get("/upstream")
    def upstream() -> None:
        raise ServiceUnavailableError("billing")

    @app.get("/bug")
    def bug() -> None:
        raise RuntimeError("gizli ayrinti: ayse@ornek.com")

    FastAPIInstrumentor.instrument_app(app, tracer_provider=TracerProvider())
    yield TestClient(app, raise_server_exceptions=False)
    FastAPIInstrumentor.uninstrument_app(app)


def _problem(response: httpx2.Response) -> dict[str, Any]:
    """Cevabın sözleşmedeki biçime uyduğunu kontrol eder ve gövdesini döner."""
    contract = yaml.safe_load(COMMON.read_text(encoding="utf-8"))
    schema = {"$ref": "#/components/schemas/Problem", "components": contract["components"]}
    body: dict[str, Any] = response.json()
    assert response.headers["content-type"] == "application/problem+json"
    assert list(Draft202012Validator(schema).iter_errors(body)) == []
    assert body["status"] == response.status_code
    return body


def test_bilinen_hata_sozlesmedeki_bicimde_doner(client: TestClient) -> None:
    response = client.get("/credit", headers=TRACEPARENT)

    assert _problem(response) == {
        "type": "/problems/insufficient-credit",
        "title": "Insufficient credit",
        "status": 402,
        "code": "insufficient_credit",
        "detail": "Available credit is 12.",
        "trace_id": TRACE_ID,
    }


def test_hata_ek_alan_ve_baslik_tasiyabilir(client: TestClient) -> None:
    response = client.get("/in-progress")

    assert _problem(response)["message_id"] == "m-1"
    assert response.headers["retry-after"] == "2"


def test_gecersiz_alanlar_yollari_ve_kodlariyla_listelenir(client: TestClient) -> None:
    response = client.post("/items", json={"parts": [{"text": "kisa"}, {"text": "ayse@ornek.com"}]})

    body = _problem(response)
    assert (body["status"], body["code"]) == (422, "validation_failed")
    assert [(e["field"], e["code"]) for e in body["errors"]] == [
        ("title", "required"),
        ("parts[1].text", "too_long"),
    ]


def test_dogrulama_hatasi_gonderilen_degeri_geri_yazmaz(client: TestClient) -> None:
    response = client.post("/items", json={"title": "x", "parts": [{"text": "ayse@ornek.com"}]})

    assert "ayse" not in response.text


def test_bozuk_json_400_alir(client: TestClient) -> None:
    response = client.post(
        "/items", content=b"{bozuk", headers={"content-type": "application/json"}
    )

    body = _problem(response)
    assert (body["status"], body["code"]) == (400, "bad_request")


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [("GET", "/yok", 404, "not_found"), ("DELETE", "/credit", 405, "method_not_allowed")],
)
def test_framework_hatalari_da_ayni_bicimdedir(
    client: TestClient, method: str, path: str, status: int, code: str
) -> None:
    body = _problem(client.request(method, path))

    assert (body["status"], body["code"]) == (status, code)


def test_ulasilamayan_servis_503_doner_adi_soylenmez(client: TestClient) -> None:
    response = client.get("/upstream")

    body = _problem(response)
    assert (body["status"], body["code"]) == (503, "service_unavailable")
    assert "billing" not in response.text


def test_beklenmeyen_hatanin_ayrintisi_yalnizca_loga_yazilir(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR, logger="codit_platform.problems"):
        response = client.get("/bug", headers=TRACEPARENT)

    body = _problem(response)
    assert (body["status"], body["code"]) == (500, "internal_error")
    assert body["trace_id"] == TRACE_ID
    assert "gizli" not in response.text
    (record,) = [r for r in caplog.records if r.name == "codit_platform.problems"]
    assert record.getMessage() == "request.unhandled_error"
    assert record.exc_info is not None
