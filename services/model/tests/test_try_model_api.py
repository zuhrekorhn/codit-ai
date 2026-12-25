"""POST /v1/admin/models/{model_id}/try: gerçek uygulama ve PostgreSQL ile, LiteLLM taklit."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from sqlalchemy import Engine, create_engine, func, insert, select, text, update

from model_service.adapters.tables import model_tries, models, outbox, provider_keys
from model_service.seed import FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/models"
TRY = f"{URL}/{FAKE_MODEL_ID}/try"
EVENT = Path(__file__).parents[3] / "contracts/events/model.tried.v1.json"
MER = {"choices": [{"delta": {"content": "Mer"}}]}
HABA = {"choices": [{"delta": {"content": "haba"}}]}
STOP: dict[str, Any] = {"choices": [{"delta": {}, "finish_reason": "stop"}]}
USAGE: dict[str, Any] = {
    "choices": [],
    "usage": {
        "prompt_tokens": 20,
        "completion_tokens": 50,
        "completion_tokens_details": {"reasoning_tokens": 40},
        "prompt_tokens_details": {"cached_tokens": 0},
    },
}


class Silent(httpx2.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        await asyncio.sleep(30)
        yield b""


class TimedOut(httpx2.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b": ping\n\n"
        raise httpx2.ReadTimeout("gizli metin")


class FakeLiteLLM:
    """Listesinde yalnızca fake-chat var. answer değişmezse Merhaba der."""

    def __init__(self) -> None:
        self.names: list[str] | int | Exception = ["fake-chat"]
        self.answer: httpx2.Response | Exception = _stream(MER, HABA, STOP)
        self.sent: list[dict[str, Any]] = []
        # Modele istek geldiği anda çalışır.
        self.on_ask: Callable[[], None] = lambda: None

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.headers["Authorization"] == "Bearer yok"
        if request.url.path == "/v1/models":
            if isinstance(self.names, Exception):
                raise self.names
            if isinstance(self.names, int):
                return httpx2.Response(self.names)
            return httpx2.Response(200, json={"data": [{"id": name} for name in self.names]})
        self.sent.append(json.loads(request.content))
        self.on_ask()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def _stream(*chunks: dict[str, Any]) -> httpx2.Response:
    lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    return httpx2.Response(200, content="".join([*lines, "data: [DONE]\n\n"]).encode())


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def litellm_transport(litellm: FakeLiteLLM) -> httpx2.AsyncBaseTransport:
    return httpx2.MockTransport(litellm)


def _set(url: str, **values: Any) -> None:
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(update(models).where(models.c.id == FAKE_MODEL_ID).values(**values))
    engine.dispose()


def _events(engine: Engine, *, ready: bool) -> list[dict[str, Any]]:
    """Denemelerin olayları, sözleşmeye uydukları denetlenerek. ready: gönderilmeye hazır olanlar,
    değilse sonucu beklenenler."""
    waiting = outbox.c.next_attempt_at > func.now()
    with engine.connect() as connection:
        rows = connection.execute(select(outbox).where(~waiting if ready else waiting)).all()
    schema = json.loads(EVENT.read_text(encoding="utf-8"))["properties"]["payload"]
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    for row in rows:
        assert (row.event_type, row.event_version) == ("model.tried", 1)
        # Ölçümün adını yalnızca ölçüm betikleri yazar. Sahte modelin anahtarı yoktur.
        assert row.payload.keys() == schema["properties"].keys() - {"run_name", "key_costs"}
        validator.validate(row.payload)
    return [row.payload for row in rows]


def test_calisan_modelin_cevabi_doner(admin_client: TestClient) -> None:
    response = admin_client.post(TRY)

    assert response.status_code == 200
    body = response.json()
    assert body.pop("latency_ms") >= 0
    assert body == {"error": None, "answer": "Merhaba", "usage": None, "cost": None, "image": None}


def test_denemenin_tokenlari_ve_tutari_doner(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    litellm.answer = _stream(MER, HABA, STOP, USAGE)

    body = admin_client.post(TRY).json()

    assert body["usage"] == {
        "input_tokens": 20,
        "output_tokens": 50,
        "reasoning_tokens": 40,
        "counted_by_gateway": False,
        "estimated_from_catalog": False,
        "web_search_calls": 0,
    }
    # Örnek modelin fiyatı 1 milyon token için giriş 3 $, çıkış 15 $ (seed.py).
    # 20 x 300 + 50 x 1.500 = 6.000 + 75.000. Düşünme çıkışın içindedir, ayrıca eklenmez.
    assert body["cost"] == 81_000


def test_litellmin_saydigi_deneme_tahmini_oldugunu_soyler(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    counted = {
        "prompt_tokens": 20,
        "completion_tokens": 50,
        "completion_tokens_details": {"reasoning_tokens": 0, "text_tokens": 50},
    }
    litellm.answer = _stream(MER, HABA, STOP, {"choices": [], "usage": counted})

    body = admin_client.post(TRY).json()

    assert body["usage"]["counted_by_gateway"] is True
    assert body["cost"] == 81_000


def test_istek_kisa_ve_modelin_gecit_adiyla_gider(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    admin_client.post(TRY)

    (sent,) = litellm.sent
    assert (sent["model"], sent["max_tokens"]) == ("fake-chat", 4_000)
    assert [message["role"] for message in sent["messages"]] == ["system", "user"]


def test_modelin_cevap_siniri_daha_kisaysa_o_gecerlidir(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    _set(empty_database_url, max_output_tokens=10)

    admin_client.post(TRY)

    assert litellm.sent[0]["max_tokens"] == 10


@pytest.mark.parametrize("saved", ["none", "low", "medium"])
@pytest.mark.parametrize("body", [None, {}])
def test_ayar_gonderilmezse_katalogdaki_denenir(
    admin_client: TestClient,
    litellm: FakeLiteLLM,
    empty_database_url: str,
    saved: str,
    body: dict[str, Any] | None,
) -> None:
    _set(empty_database_url, reasoning_effort=saved)

    admin_client.post(TRY, json=body)

    assert litellm.sent[0]["reasoning_effort"] == saved


def test_kaydedilmemis_ayar_denenir_ve_kaydedilmez(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    _set(empty_database_url, reasoning_effort="low")

    admin_client.post(TRY, json={"reasoning_effort": "none"})

    assert litellm.sent[0]["reasoning_effort"] == "none"
    assert admin_client.get(f"{URL}/{FAKE_MODEL_ID}").json()["reasoning_effort"] == "low"


def test_null_gonderilirse_model_ayarsiz_denenir(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    _set(empty_database_url, reasoning_effort="low")

    admin_client.post(TRY, json={"reasoning_effort": None})

    assert "reasoning_effort" not in litellm.sent[0]


@pytest.mark.parametrize("effort", ["high", "", 1])
def test_gecersiz_ayar_modele_gitmeden_reddedilir(
    admin_client: TestClient, litellm: FakeLiteLLM, effort: str | int
) -> None:
    response = admin_client.post(TRY, json={"reasoning_effort": effort})

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert response.json()["errors"] == [{"field": "reasoning_effort", "code": "invalid"}]
    assert litellm.sent == []


def test_litellmde_olmayan_ad_modele_istek_gitmeden_bulunur(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    litellm.names = ["baska-model"]

    body = admin_client.post(TRY).json()

    assert (body["error"], body["answer"]) == ("unknown_model", None)
    assert (body["usage"], body["cost"]) == (None, 0)
    assert litellm.sent == []


@pytest.mark.parametrize(
    ("answer", "error", "cost"),
    [
        (httpx2.Response(400), "rejected", 0),
        (httpx2.Response(401), "auth_failed", 0),
        (httpx2.Response(403), "auth_failed", 0),
        (httpx2.Response(404), "unknown_model", 0),
        (httpx2.Response(408), "timeout", None),
        # Tanımadığımız bir ret. Ücretsiz olduğunu söyleyemeyiz.
        (httpx2.Response(418), "rejected", None),
        (httpx2.Response(422), "rejected", 0),
        (httpx2.Response(429), "rate_limited", 0),
        (httpx2.Response(500), "provider_error", None),
        (httpx2.Response(503), "provider_error", None),
        (_stream(MER), "provider_error", None),
        (httpx2.ConnectError("gizli metin"), "provider_error", 0),
        (httpx2.Response(200, stream=TimedOut()), "timeout", None),
    ],
)
def test_modelin_hatasi_turuyle_doner(
    admin_client: TestClient,
    litellm: FakeLiteLLM,
    engine: Engine,
    answer: Any,
    error: str,
    cost: int | None,
) -> None:
    litellm.answer = answer

    response = admin_client.post(TRY)

    assert response.status_code == 200
    body = response.json()
    assert (body["error"], body["answer"]) == (error, None)
    assert (body["usage"], body["cost"]) == (None, cost)
    (event,) = _events(engine, ready=True)
    assert (event["error_code"], event["cost"]) == (error, 0)
    assert event["cost_notes"] == ([] if cost == 0 else ["cost_unknown"])


def test_susan_model_sure_sinirinda_birakilir(
    admin_client: TestClient, litellm: FakeLiteLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("model_service.application.try_model.TIME_LIMIT_SECONDS", 0.1)
    litellm.answer = httpx2.Response(200, stream=Silent())

    body = admin_client.post(TRY).json()

    assert (body["error"], body["cost"]) == ("timeout", None)
    # Windows'un saati 15 ms'lik adımlarla ilerler, 100 ms biraz eksik ölçülebilir.
    assert 50 <= body["latency_ms"] < 5_000


@pytest.mark.parametrize("names", [401, 500, 503, httpx2.ConnectError("yok")])
def test_litellme_ulasilamazsa_model_suclanmaz(
    admin_client: TestClient, litellm: FakeLiteLLM, names: int | Exception
) -> None:
    litellm.names = names

    response = admin_client.post(TRY)

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


@pytest.mark.parametrize("status", ["test", "inactive"])
def test_deneme_modelin_durumuna_bakmaz_ve_onu_degistirmez(
    admin_client: TestClient, empty_database_url: str, status: str
) -> None:
    _set(empty_database_url, status=status, deactivated_at=models.c.created_at)
    before = admin_client.get(f"{URL}/{FAKE_MODEL_ID}").json()

    assert admin_client.post(TRY).json()["error"] is None

    assert admin_client.get(f"{URL}/{FAKE_MODEL_ID}").json() == before
    assert admin_client.get("/v1/admin/model/audit-logs").json()["items"] == []


def test_video_modeli_denenmez(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    _set(empty_database_url, kind="video", context_window=None, max_output_tokens=None)

    response = admin_client.post(TRY)

    assert (response.status_code, response.json()["code"]) == (422, "kind_mismatch")
    assert litellm.sent == []


def test_olmayan_model_404_alir(admin_client: TestClient) -> None:
    response = admin_client.post(f"{URL}/{uuid.uuid4()}/try")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_denemenin_harcamasi_olaya_yazilir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine, empty_database_url: str
) -> None:
    _set(empty_database_url, reasoning_effort="low")
    litellm.answer = _stream(MER, HABA, STOP, USAGE)

    body = admin_client.post(TRY).json()

    (event,) = _events(engine, ready=True)
    uuid.UUID(event.pop("try_id"))
    assert event == {
        "model_id": str(FAKE_MODEL_ID),
        "purpose": "try",
        "error_code": None,
        "finish_reason": "stop",
        "cost": 81_000,
        "cost_notes": [],
        "usage_estimated": False,
        "latency_ms": body["latency_ms"],
        "input_tokens": 20,
        "output_tokens": 50,
        # Örnek modelin fiyatı (seed.py), USD mikro-cent.
        "input_per_mtok": 300_000_000,
        "output_per_mtok": 1_500_000_000,
        "cached_input_tokens": 0,
        "cache_write_tokens": 0,
        "cache_read_per_mtok": None,
        "cache_write_per_mtok": None,
        "reasoning_effort": "low",
        "reasoning_tokens": 40,
    }
    assert body["cost"] == event["cost"]


@pytest.mark.parametrize(
    ("effort", "notes"),
    [
        ("none", ["counted_text"]),
        # Düşünmüş olabilir. Panel de gerçek tutarın daha yüksek olabileceğini söylüyor.
        ("low", ["counted_text", "cost_unknown"]),
        (None, ["counted_text", "cost_unknown"]),
    ],
)
def test_litellmin_saydigi_denemenin_tutari_tahmin_olarak_yazilir(
    admin_client: TestClient,
    litellm: FakeLiteLLM,
    engine: Engine,
    effort: str | None,
    notes: list[str],
) -> None:
    counted = {"prompt_tokens": 20, "completion_tokens": 50}
    litellm.answer = _stream(MER, HABA, STOP, {"choices": [], "usage": counted})

    admin_client.post(TRY, json={"reasoning_effort": effort})

    (event,) = _events(engine, ready=True)
    assert (event["cost"], event["cost_notes"]) == (81_000, notes)
    assert (event["usage_estimated"], event["reasoning_effort"]) == (True, effort)


def test_token_sayisi_gelmeyen_cevabin_tutari_bilinmiyor_yazilir(
    admin_client: TestClient, engine: Engine
) -> None:
    admin_client.post(TRY)

    (event,) = _events(engine, ready=True)
    assert (event["error_code"], event["finish_reason"]) == (None, "stop")
    assert (event["input_tokens"], event["cost"]) == (None, 0)
    assert event["cost_notes"] == ["cost_unknown"]


def test_modele_gitmeyen_deneme_de_yazilir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    litellm.names = ["baska-model"]

    admin_client.post(TRY)

    (event,) = _events(engine, ready=True)
    assert (event["error_code"], event["cost"]) == ("unknown_model", 0)
    assert event["cost_notes"] == []


def test_olay_modele_istek_gitmeden_once_yazilir_ve_sonucu_bekler(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    """model istek sürerken çökerse bu olay olduğu gibi gider ve harcama gizli kalmaz."""
    during: list[dict[str, Any]] = []
    litellm.on_ask = lambda: during.extend(_events(engine, ready=False))
    litellm.answer = _stream(MER, HABA, STOP, USAGE)

    admin_client.post(TRY)

    (waiting,) = during
    assert (waiting["error_code"], waiting["latency_ms"]) == ("interrupted", None)
    assert (waiting["cost"], waiting["cost_notes"]) == (0, ["cost_unknown"])
    (event,) = _events(engine, ready=True)
    assert event["try_id"] == waiting["try_id"]
    assert _events(engine, ready=False) == []


def test_sonuc_yazilamazsa_da_admin_cevabi_gorur(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    """Ücret ödendi, admin sonucu görmeli. Bekleyen olay süresi dolunca "bilinmiyor" diye gider."""

    def break_outbox() -> None:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE tbl_outbox RENAME TO tbl_outbox_yok"))

    litellm.on_ask = break_outbox

    response = admin_client.post(TRY)

    assert (response.status_code, response.json()["answer"]) == (200, "Merhaba")


@pytest.mark.parametrize("names", [503, httpx2.ConnectError("yok")])
def test_litellme_ulasilamazsa_olay_yazilmaz(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine, names: int | Exception
) -> None:
    litellm.names = names

    admin_client.post(TRY)

    assert _events(engine, ready=True) + _events(engine, ready=False) == []


DOLLAR = 100_000_000


def _spent(client: TestClient) -> int:
    spent: int = client.get("/v1/admin/eval-sets").json()["budget"]["spent_this_month"]
    return spent


def _spend(engine: Engine, cost: int, *, months_ago: int = 0) -> None:
    age = text(f"interval '{months_ago * 32} days'")
    with engine.begin() as connection:
        connection.execute(
            insert(model_tries).values(id=uuid.uuid4(), cost=cost, tried_at=func.now() - age)
        )


def test_denemenin_tutari_aylik_harcamaya_eklenir(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    _set(empty_database_url, provider="openai")
    litellm.answer = _stream(MER, HABA, STOP, USAGE)

    admin_client.post(TRY)

    assert _spent(admin_client) == 81_000


def test_aylik_sinir_dolunca_deneme_modele_gitmez(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine, empty_database_url: str
) -> None:
    _set(empty_database_url, provider="openai")
    _spend(engine, 10 * DOLLAR)

    response = admin_client.post(TRY)

    assert (response.status_code, response.json()["code"]) == (422, "eval_budget_exceeded")
    assert litellm.sent == []
    assert _events(engine, ready=True) == _events(engine, ready=False) == []


def test_gecen_ayin_denemeleri_bu_ayin_sinirindan_dusmez(
    admin_client: TestClient, engine: Engine, empty_database_url: str
) -> None:
    _set(empty_database_url, provider="openai")
    _spend(engine, 10 * DOLLAR, months_ago=1)

    assert admin_client.post(TRY).status_code == 200


def test_sahte_model_sinir_doluyken_de_denenir_ve_sayilmaz(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    litellm.answer = _stream(MER, HABA, STOP, USAGE)
    _spend(engine, 10 * DOLLAR)

    assert admin_client.post(TRY).status_code == 200
    assert _spent(admin_client) == 10 * DOLLAR


def _add_openai_keys(engine: Engine, *, closed: int | None = None) -> dict[int, str]:
    """Modeli OpenAI'ın yapar ve ona iki anahtar ekler. Yuva numaralarına göre kimlikler."""
    ids = {number: uuid.uuid4() for number in (1, 2)}
    with engine.begin() as connection:
        connection.execute(
            update(models)
            .where(models.c.id == FAKE_MODEL_ID)
            .values(provider="openai", gateway_model_name="openai/gpt-7")
        )
        for number, key_id in ids.items():
            connection.execute(
                insert(provider_keys).values(
                    id=key_id,
                    provider="openai",
                    slot=number,
                    name=f"Anahtar {number}",
                    is_active=number != closed,
                )
            )
    return {number: str(key_id) for number, key_id in ids.items()}


@pytest.mark.parametrize(
    ("names", "closed"),
    [(["openai-2/gpt-7"], None), (["openai/gpt-7", "openai-2/gpt-7"], 1)],
    ids=["ilk-anahtar-modeli-acmiyor", "ilk-anahtar-kapali"],
)
def test_deneme_modeli_acan_acik_anahtarla_gider(
    admin_client: TestClient,
    litellm: FakeLiteLLM,
    engine: Engine,
    names: list[str],
    closed: int | None,
) -> None:
    ids = _add_openai_keys(engine, closed=closed)
    litellm.names = names
    litellm.answer = _stream(MER, HABA, STOP, USAGE)

    body = admin_client.post(TRY).json()

    assert (body["error"], [sent["model"] for sent in litellm.sent]) == (None, ["openai-2/gpt-7"])
    with engine.connect() as connection:
        payload = connection.execute(select(outbox.c.payload)).scalar_one()
    assert payload["key_costs"] == [{"key_id": ids[2], "cost": body["cost"]}]
