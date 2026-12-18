"""model servisine giden istekler ve akan cevabın okunması. Ağ MockTransport ile taklit edilir."""

import json
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient, ServiceUnavailableError

from chat_service.adapters.model_service import HttpModelService
from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    CompletionRequest,
    ContextTooLongError,
    Estimate,
    ModelNotAvailableError,
    TextChunk,
)
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import ModelPreference, Selection
from chat_service.domain.history import HistoryMessage

pytestmark = pytest.mark.anyio
ANSWER, MODEL, BACKUP = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
SELECTION = Selection("auto", None, MODEL, BACKUP, None, "none")
SELECTION_JSON = {
    "selection_mode": "auto",
    "requested_model_id": None,
    "primary_model_id": str(MODEL),
    "fallback_model_id": str(BACKUP),
    "task_type": None,
    "classifier_version": "none",
}
HISTORY = (HistoryMessage("user", (TextPart("Merhaba"),)),)
HISTORY_JSON = [{"role": "user", "content": [{"type": "text", "text": "Merhaba"}]}]
REQUEST = CompletionRequest(
    ANSWER, HISTORY, SELECTION, 4096, datetime(2026, 12, 14, 9, 5, tzinfo=UTC)
)
USAGE = {
    "model_id": str(MODEL),
    "fallback_from_model_id": None,
    "input_tokens": 12,
    "output_tokens": 7,
    "input_per_mtok": 300,
    "output_per_mtok": 1500,
    "cost": 2,
    "usage_estimated": False,
    "latency_ms": 840,
    "system_prompt_version": "v1",
    # Seçim alanları istekten aynen döner, chat onları zaten biliyor.
    "selection_mode": "auto",
    "requested_model_id": None,
    "task_type": None,
    "classifier_version": "none",
}
# Satır ayırıcısıdır ama JSON içinde olduğu gibi geçebilir, akışı bölmemeli.
LINE_SEPARATOR = chr(0x2028)
CACHE = {
    "cached_input_tokens": 0,
    "cache_write_tokens": 0,
    "cache_read_per_mtok": None,
    "cache_write_per_mtok": 375,
}
DONE = USAGE | CACHE | {"finish_reason": "stop"}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Body(httpx2.AsyncByteStream):
    """Verilen parçaları sırayla akıtır. Parça bir istisnaysa bağlantı orada kopar."""

    def __init__(self, *parts: bytes | Exception) -> None:
        self._parts = parts

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for part in self._parts:
            if isinstance(part, Exception):
                raise part
            yield part


def _event(name: str, data: dict[str, Any]) -> bytes:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()


def _service(handler: Callable[[httpx2.Request], httpx2.Response]) -> HttpModelService:
    transport = httpx2.MockTransport(handler)
    client = ServiceClient("model", "http://model", transport=transport, retry_base_delay=0)
    return HttpModelService(client)


async def _read(
    answer: httpx2.Response | Exception,
) -> list[TextChunk | AnswerDone | AnswerFailed]:
    def handler(_: httpx2.Request) -> httpx2.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    return [event async for event in _service(handler).complete(REQUEST)]


def _stream(*parts: bytes | Exception) -> httpx2.Response:
    return httpx2.Response(200, stream=Body(*parts))


async def test_tahmin_secimi_ve_tutari_getirir() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        body = {"estimated_cost": 900, "max_output_tokens": 4096, "selection": SELECTION_JSON}
        return httpx2.Response(200, json=body)

    estimate = await _service(handler).estimate(ANSWER, ModelPreference("manual", MODEL), HISTORY)

    assert estimate == Estimate(900, 4096, SELECTION)
    assert requests[0].url.path == "/internal/completions/estimate"
    assert json.loads(requests[0].content) == {
        "message_id": str(ANSWER),
        "selection_mode": "manual",
        "requested_model_id": str(MODEL),
        "messages": HISTORY_JSON,
    }


@pytest.mark.parametrize(
    ("status", "code", "error"),
    [
        (422, "model_not_available", ModelNotAvailableError),
        (422, "context_too_long", ContextTooLongError),
        (422, "validation_failed", ServiceUnavailableError),
        (403, "forbidden", ServiceUnavailableError),
        (503, "service_unavailable", ServiceUnavailableError),
    ],
)
async def test_tahmin_hatasi_cevrilir(status: int, code: str, error: type[Exception]) -> None:
    service = _service(lambda _: httpx2.Response(status, json={"code": code}))

    with pytest.raises(error):
        await service.estimate(ANSWER, ModelPreference("auto", None), HISTORY)


async def test_cevap_istegi_sozlesmedeki_gibi_gider() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return _stream(_event("done", DONE))

    _ = [event async for event in _service(handler).complete(REQUEST)]

    assert requests[0].url.path == "/internal/completions"
    assert json.loads(requests[0].content) == {
        "message_id": str(ANSWER),
        "messages": HISTORY_JSON,
        "selection": SELECTION_JSON,
        "max_output_tokens": 4096,
        "deadline_at": "2026-12-14T09:05:00+00:00",
    }


async def test_parcalar_ve_sonuc_sirayla_gelir() -> None:
    stream = _event("delta", {"text": "Mer" + LINE_SEPARATOR}) + b": ping\n\n"
    stream += _event("delta", {"text": "haba"}) + _event("done", DONE)

    # Ağ akışı her yerden, harflerin ortasından bile bölebilir.
    events = await _read(_stream(*(stream[i : i + 7] for i in range(0, len(stream), 7))))

    assert events == [
        TextChunk("Mer" + LINE_SEPARATOR),
        TextChunk("haba"),
        AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, 375, 2, False, 840, "v1"),
    ]


async def test_dusunme_ayari_ve_miktari_sonucla_gelir() -> None:
    (done,) = await _read(
        _stream(_event("done", DONE | {"reasoning_effort": "low", "reasoning_tokens": 5}))
    )
    (failed,) = await _read(
        _stream(_event("error", USAGE | {"code": "timeout", "reasoning_effort": "none"}))
    )

    assert isinstance(done, AnswerDone)
    assert (done.reasoning_effort, done.reasoning_tokens) == ("low", 5)
    assert isinstance(failed, AnswerFailed)
    assert failed.reasoning_effort == "none"


async def test_ek_tutar_ve_nedenleri_sonucla_gelir() -> None:
    extra = {"platform_cost": 57_000, "cost_notes": ["counted_text", "hidden_thinking"]}

    (done,) = await _read(_stream(_event("done", DONE | extra)))
    (failed,) = await _read(_stream(_event("error", USAGE | extra | {"code": "timeout"})))

    for result in (done, failed):
        assert isinstance(result, AnswerDone | AnswerFailed)
        assert result.platform_cost == 57_000
        assert result.cost_notes == ("counted_text", "hidden_thinking")
        assert result.latency_ms == 840


async def test_ek_tutari_gondermeyen_eski_model_surumunun_tutari_kesin_sayilmaz() -> None:
    (done,) = await _read(_stream(_event("done", DONE)))

    assert isinstance(done, AnswerDone)
    # None "bilmiyorum" demektir, boş liste "tutar kesin" demek olurdu.
    assert (done.platform_cost, done.cost_notes) == (0, None)


async def test_dusunme_alanlarini_gondermeyen_eski_model_surumu_de_okunur() -> None:
    (done,) = await _read(_stream(_event("done", DONE)))

    assert isinstance(done, AnswerDone)
    assert (done.reasoning_effort, done.reasoning_tokens) == (None, None)


async def test_modelin_hatasi_kullanimiyla_gelir() -> None:
    failed = USAGE | {"code": "provider_error", "fallback_from_model_id": str(BACKUP)}

    events = await _read(_stream(_event("error", failed)))

    assert events == [
        AnswerFailed(
            "provider_error", MODEL, BACKUP, 12, 7, 300, 1500, 2, False, "v1", latency_ms=840
        )
    ]


@pytest.mark.parametrize(
    "ending", [(), (httpx2.ReadError("koptu"),)], ids=["sonucsuz-kapandi", "ag-hatasi"]
)
async def test_sonuc_gelmeden_biten_akis_kopmus_sayilir(ending: tuple[Exception, ...]) -> None:
    events = await _read(_stream(_event("delta", {"text": "Mer"}), *ending))

    assert events == [
        TextChunk("Mer"),
        AnswerFailed(
            "connection_lost",
            MODEL,
            None,
            None,
            None,
            None,
            None,
            0,
            True,
            None,
            cost_notes=("cost_unknown",),
        ),
    ]


@pytest.mark.parametrize(
    "answer",
    [httpx2.Response(409, json={}), httpx2.Response(503), httpx2.ConnectError("yok")],
    ids=["409", "503", "ulasilamiyor"],
)
async def test_kabul_edilmeyen_istek_model_unavailable_olur(
    answer: httpx2.Response | Exception,
) -> None:
    assert await _read(answer) == [
        AnswerFailed(
            "model_unavailable",
            MODEL,
            None,
            None,
            None,
            None,
            None,
            0,
            False,
            None,
            cost_notes=("cost_unknown",),
        )
    ]


async def test_bozuk_olayin_hatasi_metni_tasimaz() -> None:
    with pytest.raises(ValueError, match="delta") as caught:
        await _read(_stream(_event("delta", {"metin": "gizli"})))

    assert "gizli" not in str(caught.value)
    assert caught.value.__context__ is None


async def test_durdurma_istegi_modele_gider() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(202)

    await _service(handler).cancel(ANSWER)

    assert [(request.method, request.url.path) for request in requests] == [
        ("POST", f"/internal/completions/{ANSWER}/cancel")
    ]


@pytest.mark.parametrize(
    ("answer", "attempts"),
    [(httpx2.Response(503), 3), (httpx2.ConnectError("yok"), 3), (httpx2.Response(403), 1)],
    ids=["redis-kapali", "ulasilamiyor", "yetki-yok"],
)
async def test_iletilemeyen_durdurma_hata_vermez(
    answer: httpx2.Response | Exception, attempts: int, caplog: pytest.LogCaptureFixture
) -> None:
    calls = 0

    def handler(_: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        if isinstance(answer, Exception):
            raise answer
        return answer

    await _service(handler).cancel(ANSWER)

    assert calls == attempts
    assert "model.cancel_not_delivered" in caplog.messages
