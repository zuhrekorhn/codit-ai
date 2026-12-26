"""model servisine giden istekler ve akan cevabın okunması. Ağ MockTransport ile taklit edilir."""

import json
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient, ServiceUnavailableError

from chat_service.adapters.model_service import HttpModelService, messages_json
from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    AnswerPart,
    AnswerSpending,
    CompletionRequest,
    ContextTooLongError,
    CostLimitTooLowError,
    Estimate,
    KeyCost,
    LoadedImage,
    ModelNotAvailableError,
    SearchProgress,
    TextChunk,
)
from chat_service.domain.content import TextPart, WebSearch, WebSource
from chat_service.domain.conversation import ModelPreference, Selection
from chat_service.domain.history import AttachedImage, HistoryMessage
from chat_service.domain.route import TaskGuess
from chat_service.ports.model_service import SpendingUnavailableError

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
    "web_search": False,
}
HISTORY = (HistoryMessage("user", (TextPart("Merhaba"),)),)
HISTORY_JSON = [{"role": "user", "content": [{"type": "text", "text": "Merhaba"}]}]
CONVERSATION = uuid.uuid4()
REQUEST = CompletionRequest(
    ANSWER, HISTORY, SELECTION, 4096, datetime(2026, 12, 14, 9, 5, tzinfo=UTC), CONVERSATION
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
SEARCHED = {"web_search_calls": 2, "web_search_cost": 2_000_000, "web_search_per_call": 1_000_000}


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
    return HttpModelService(client, spending=client)


async def _read(
    answer: httpx2.Response | Exception,
) -> list[AnswerPart]:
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

    estimate = await _service(handler).estimate(
        ANSWER,
        ModelPreference("manual", MODEL),
        HISTORY,
        max_output_tokens=2_000,
        max_cost=700,
        task=TaskGuess("coding", "llm-v1/gpt-6-luna/low"),
        summary="Logo yeşil.",
        earlier_task_types=[None, "math"],
        ignore_task_rules=True,
    )

    assert estimate == Estimate(900, 4096, SELECTION)
    assert requests[0].url.path == "/internal/completions/estimate"
    assert json.loads(requests[0].content) == {
        "message_id": str(ANSWER),
        "selection_mode": "manual",
        "requested_model_id": str(MODEL),
        "messages": HISTORY_JSON,
        "summary": "Logo yeşil.",
        "max_output_tokens": 2_000,
        "max_cost": 700,
        "web_search": True,
        "task_type": "coding",
        "classifier_version": "llm-v1/gpt-6-luna/low",
        "earlier_task_types": [None, "math"],
        "ignore_task_rules": True,
    }


@pytest.mark.parametrize(
    ("preference", "wanted"),
    [
        (ModelPreference("auto", None), True),
        (ModelPreference("auto", None, web_search=False), False),
        # Misafir tercih yapmaz, onda arama hep istenir.
        (None, True),
    ],
)
async def test_arama_tercihi_tahminle_gider_ve_karari_model_verir(
    preference: ModelPreference | None, wanted: bool
) -> None:
    asked: list[bool] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        asked.append(json.loads(request.content)["web_search"])
        selection = SELECTION_JSON | {"web_search": True}
        body = {"estimated_cost": 900, "max_output_tokens": 4096, "selection": selection}
        return httpx2.Response(200, json=body | {"web_search_off": "credit"})

    estimate = await _service(handler).estimate(ANSWER, preference, HISTORY)

    assert asked == [wanted]
    assert (estimate.selection.web_search, estimate.web_search_off) == (True, "credit")


@pytest.mark.parametrize(
    ("status", "code", "error"),
    [
        (422, "model_not_available", ModelNotAvailableError),
        (422, "context_too_long", ContextTooLongError),
        (422, "cost_limit_too_low", CostLimitTooLowError),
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
        "summary": None,
        "selection": SELECTION_JSON,
        "max_output_tokens": 4096,
        "deadline_at": "2026-12-14T09:05:00+00:00",
        "conversation_id": str(CONVERSATION),
    }


def test_okunan_gorselin_baytlari_okunamayanin_yalnizca_olcusu_gider() -> None:
    read, unread = (AttachedImage(uuid.uuid4(), 640, 480) for _ in range(2))
    message = HistoryMessage("user", (TextPart("Bu ne?"),), (read, unread))

    (body,) = messages_json([message], {read.file_id: LoadedImage("image/png", b"ABC")})

    size = {"type": "image", "width": 640, "height": 480}
    assert body["content"] == [
        size | {"content_type": "image/png", "data": "QUJD"},
        size | {"content_type": None, "data": None},
        {"type": "text", "text": "Bu ne?"},
    ]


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


async def test_aramanin_durumu_kaynaklari_ve_ucreti_gelir() -> None:
    sources = [{"url": "https://www.tcmb.gov.tr/kurlar", "title": "Kurlar"}]
    events = await _read(
        _stream(
            _event("search", {"status": "started"}),
            _event("search", {"status": "done"}),
            _event("done", DONE | SEARCHED | {"sources": sources}),
        )
    )
    (failed,) = await _read(_stream(_event("error", USAGE | SEARCHED | {"code": "timeout"})))

    *progress, done = events
    assert progress == [SearchProgress("started"), SearchProgress("done")]
    assert isinstance(done, AnswerDone)
    assert done.web_search == WebSearch((WebSource("https://www.tcmb.gov.tr/kurlar", "Kurlar"),))
    for result in (done, failed):
        assert isinstance(result, AnswerDone | AnswerFailed)
        assert (result.web_search_calls, result.web_search_cost) == (2, 2_000_000)
        assert result.web_search_per_call == 1_000_000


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
    [
        httpx2.Response(422, json={}),
        httpx2.Response(503),
        httpx2.ConnectError("yok"),
        httpx2.ConnectTimeout("yok"),
    ],
    ids=["422", "503", "ulasilamiyor", "baglanti-suresi"],
)
async def test_baslamayan_istegin_harcamasi_kesin_sifirdir(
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
            cost_notes=(),
        )
    ]


async def test_zaten_uretilen_mesajin_harcamasi_bilinmez() -> None:
    (failed,) = await _read(httpx2.Response(409, json={}))

    assert failed == AnswerFailed.without_usage(MODEL, "model_unavailable")
    assert isinstance(failed, AnswerFailed)
    assert failed.spending_unknown


async def test_istek_gittikten_sonra_kopan_baglantinin_harcamasi_bilinmez() -> None:
    # model isteği almış ve sağlayıcıyı çağırmış olabilir.
    for error in (httpx2.ReadTimeout("sustu"), httpx2.RemoteProtocolError("kapandı")):
        assert await _read(error) == [AnswerFailed.without_usage(MODEL, "connection_lost")]


SPENDING = {
    "state": "running",
    "model_id": str(BACKUP),
    "fallback_from_model_id": str(MODEL),
    "input_tokens": None,
    "output_tokens": None,
    "input_per_mtok": None,
    "output_per_mtok": None,
    "cost": 0,
    "platform_cost": 60_000,
    "cost_notes": ["hidden_thinking", "cost_unknown"],
    "usage_estimated": False,
    "latency_ms": 12,
    "system_prompt_version": "v1",
    "reasoning_effort": "low",
}


async def _spending(answer: httpx2.Response) -> AnswerSpending | None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert (request.method, request.url.path) == (
            "GET",
            f"/internal/completions/{ANSWER}/spending",
        )
        return answer

    return await _service(handler).spending(ANSWER)


async def test_harcama_modelden_okunur() -> None:
    notes = ("hidden_thinking", "cost_unknown")

    assert await _spending(httpx2.Response(200, json=SPENDING)) == AnswerSpending(
        True, BACKUP, MODEL, None, None, None, None, 0, 60_000, notes, False, 12, "v1", "low"
    )


async def test_aramanin_ucreti_harcama_kaydindan_da_okunur() -> None:
    spending = await _spending(httpx2.Response(200, json=SPENDING | SEARCHED))

    assert spending is not None
    assert (spending.web_search_calls, spending.web_search_cost) == (2, 2_000_000)


async def test_anahtarlara_bolunen_tutar_her_sonuctan_okunur() -> None:
    split = {"key_costs": [{"key_id": str(BACKUP), "cost": 9}]}
    (done,) = await _read(_stream(_event("done", DONE | split)))
    (failed,) = await _read(_stream(_event("error", USAGE | split | {"code": "timeout"})))
    spending = await _spending(httpx2.Response(200, json=SPENDING | split))

    for result in (done, failed, spending):
        assert isinstance(result, AnswerDone | AnswerFailed | AnswerSpending)
        assert result.key_costs == (KeyCost(BACKUP, 9),)


async def test_ilk_modelin_tutari_her_sonuctan_okunur() -> None:
    split = {"platform_cost": 12, "fallback_from_cost": 9}
    (done,) = await _read(_stream(_event("done", DONE | split)))
    (failed,) = await _read(_stream(_event("error", USAGE | split | {"code": "timeout"})))
    spending = await _spending(httpx2.Response(200, json=SPENDING | split))
    (old,) = await _read(_stream(_event("done", DONE)))

    for result, expected in ((done, 9), (failed, 9), (spending, 9), (old, 0)):
        assert isinstance(result, AnswerDone | AnswerFailed | AnswerSpending)
        assert result.fallback_from_cost == expected


async def test_kaydi_olmayan_harcama_bilinmez() -> None:
    assert await _spending(httpx2.Response(404, json={})) is None


@pytest.mark.parametrize(
    "answer",
    [httpx2.Response(503), httpx2.Response(403, json={}), httpx2.Response(200, json={})],
    ids=["503", "yetki-yok", "okunamayan-kayit"],
)
async def test_okunamayan_harcama_hata_verir(answer: httpx2.Response) -> None:
    with pytest.raises(SpendingUnavailableError):
        await _spending(answer)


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
