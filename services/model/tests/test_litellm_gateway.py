"""LiteLLM'in akan cevabının okunması.

Satırlar 13 Aralık 2026'da LiteLLM v1.113.1'den alındı, kimlik gibi kullanılmayan alanlar
çıkarıldı. Ağ httpx2.MockTransport ile taklit edilir.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing
from typing import Any

import httpx2
import pytest

from model_service.adapters.litellm import LiteLLMGateway
from model_service.domain.completion import Finished, ProviderError, StreamPart, TextChunk
from model_service.domain.message import ChatMessage, InputImage
from model_service.domain.selection import ReasoningEffort
from model_service.domain.usage import TokenUsage

pytestmark = pytest.mark.anyio
MESSAGES = [ChatMessage("user", "Selam"), ChatMessage("assistant", "Merhaba")]
MER = '{"choices":[{"index":0,"delta":{"content":"Mer","role":"assistant"},"finish_reason":null}]}'
HABA = '{"choices":[{"index":0,"delta":{"content":"haba"},"finish_reason":null}]}'
STOP = '{"choices":[{"finish_reason":"stop","index":0,"delta":{}}]}'
USAGE = '{"choices":[],"usage":{"completion_tokens":22,"prompt_tokens":9,"total_tokens":31}}'
BROKEN = '{"error":{"message":"Stream ended before a finish_reason","code":"500"}}'
DONE = "[DONE]"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Body(httpx2.AsyncByteStream):
    """Verilen parçaları sırayla akıtır. Parça bir istisnaysa bağlantı orada kopar."""

    def __init__(self, *parts: bytes | Exception) -> None:
        self._parts = parts
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for part in self._parts:
            if isinstance(part, Exception):
                raise part
            yield part

    async def aclose(self) -> None:
        self.closed = True


def _sse(*lines: str) -> bytes:
    return "".join(f"data: {line}\n\n" for line in lines).encode()


class FakeLiteLLM:
    """Model adına göre cevap verir: sayı durum kodudur, Body akan cevaptır."""

    def __init__(self, **answers: int | Body | Exception) -> None:
        self._answers = answers
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        answer = self._answers[json.loads(request.content)["model"]]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return httpx2.Response(answer, json={"error": {"message": "gizli metin"}})
        return httpx2.Response(200, stream=answer)

    def gateway(self) -> LiteLLMGateway:
        transport = httpx2.MockTransport(self)
        return LiteLLMGateway("http://litellm:4000", "sk-test", transport=transport)


async def _read(
    gateway: LiteLLMGateway, model: str = "m", effort: ReasoningEffort | None = None
) -> Sequence[StreamPart]:
    async with aclosing(gateway.stream(model, "Kısa yaz.", MESSAGES, 100, effort)) as stream:
        return [part async for part in stream]


async def test_gorsel_metinden_once_ve_yuksek_ayrintiyla_gider() -> None:
    litellm = FakeLiteLLM(m=Body(_sse(STOP, USAGE, DONE)))
    photo = InputImage(640, 480, "image/jpeg", "QUJD")
    messages = [ChatMessage("user", "Bu ne?", (photo,)), ChatMessage("user", "", (photo,))]

    async with aclosing(litellm.gateway().stream("m", "Kısa yaz.", messages, 100, None)) as stream:
        [part async for part in stream]

    image = {"url": "data:image/jpeg;base64,QUJD", "detail": "high"}
    _, asked, wordless = json.loads(litellm.requests[0].content)["messages"]
    assert asked["content"] == [
        {"type": "image_url", "image_url": image},
        {"type": "text", "text": "Bu ne?"},
    ]
    assert wordless["content"] == [{"type": "image_url", "image_url": image}]


MARK = {"cache_control": {"type": "ephemeral"}}


async def _marked_messages(messages: Sequence[ChatMessage]) -> list[dict[str, Any]]:
    litellm = FakeLiteLLM(m=Body(_sse(STOP, USAGE, DONE)))
    stream = litellm.gateway().stream("m", "Kısa yaz.", messages, 100, None, 0, cache_prompt=True)
    async with aclosing(stream):
        [part async for part in stream]
    sent: list[dict[str, Any]] = json.loads(litellm.requests[0].content)["messages"]
    return sent


async def test_onbellek_isareti_sistem_promptuna_ve_son_mesaja_konur() -> None:
    assert await _marked_messages(MESSAGES) == [
        {"role": "system", "content": [{"type": "text", "text": "Kısa yaz.", **MARK}]},
        {"role": "user", "content": "Selam"},
        {"role": "assistant", "content": [{"type": "text", "text": "Merhaba", **MARK}]},
    ]


@pytest.mark.parametrize("text", ["Bu ne?", ""], ids=["metinli", "metinsiz"])
async def test_gorselli_mesajda_isaret_son_parcadadir(text: str) -> None:
    photo = InputImage(640, 480, "image/jpeg", "QUJD")

    *_, last = await _marked_messages([ChatMessage("user", text, (photo,))])

    *others, final = last["content"]
    assert final["cache_control"] == MARK["cache_control"]
    assert not any("cache_control" in part for part in others)


async def _answer(*parts: bytes | Exception) -> Sequence[StreamPart]:
    return await _read(FakeLiteLLM(m=Body(*parts)).gateway())


async def test_cevap_parca_parca_gelir_ve_token_sayilariyla_biter() -> None:
    assert await _answer(_sse(MER, HABA, STOP, USAGE, DONE)) == [
        TextChunk("Mer"),
        TextChunk("haba"),
        # Ayrıntısı olmayan sayı sağlayıcıdan gelmemiş olabilir, kesin sayılmaz.
        Finished("stop", TokenUsage(9, 22, counted_by_gateway=True)),
    ]


async def test_ayar_yokken_istek_yalnizca_modeli_gecmisi_ve_siniri_tasir() -> None:
    litellm = FakeLiteLLM(m=Body(_sse(STOP, USAGE, DONE)))

    await _read(litellm.gateway())

    (request,) = litellm.requests
    assert request.url == "http://litellm:4000/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer sk-test"
    assert json.loads(request.content) == {
        "model": "m",
        "messages": [
            {"role": "system", "content": "Kısa yaz."},
            {"role": "user", "content": "Selam"},
            {"role": "assistant", "content": "Merhaba"},
        ],
        "max_tokens": 100,
        "stream": True,
        "stream_options": {"include_usage": True},
        "store": False,
    }


@pytest.mark.parametrize("effort", ["none", "low", "medium"])
async def test_dusunme_ayari_istekte_gider(effort: ReasoningEffort) -> None:
    litellm = FakeLiteLLM(m=Body(_sse(STOP, USAGE, DONE)))

    await _read(litellm.gateway(), effort=effort)

    assert json.loads(litellm.requests[0].content)["reasoning_effort"] == effort


async def test_onbellek_tokenlari_okunur() -> None:
    usage = (
        '{"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":5,'
        '"prompt_tokens_details":{"cached_tokens":40,"cache_creation_tokens":30}}}'
    )

    parts = await _answer(_sse(STOP, usage, DONE))

    assert parts == [Finished("stop", TokenUsage(100, 5, 40, 30))]


@pytest.mark.parametrize(
    ("details", "counted"), [("null", True), ('{"cached_tokens":null}', False)]
)
async def test_bos_onbellek_bilgisi_sifir_sayilir(details: str, counted: bool) -> None:
    usage = (
        '{"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":5,'
        f'"prompt_tokens_details":{details}}}}}'
    )

    assert await _answer(_sse(STOP, usage, DONE)) == [
        Finished("stop", TokenUsage(100, 5, counted_by_gateway=counted))
    ]


# Üç satır da LiteLLM v1.113.1'in çıktısıdır (scripts/litellm_usage_check.py).
@pytest.mark.parametrize(
    ("details", "counted"),
    [
        pytest.param(
            '"completion_tokens_details":{"reasoning_tokens":0,"text_tokens":5}',
            True,
            id="litellm-saydi",
        ),
        pytest.param(
            '"completion_tokens_details":{"reasoning_tokens":0},'
            '"prompt_tokens_details":{"cached_tokens":0}',
            False,
            id="saglayici-dusunmedi",
        ),
        pytest.param(
            '"completion_tokens_details":{"reasoning_tokens":1},'
            '"prompt_tokens_details":{"cached_tokens":0}',
            False,
            id="saglayici-dusundu",
        ),
    ],
)
async def test_litellmin_kendi_saydigi_cevap_taninir(details: str, counted: bool) -> None:
    usage = '{"choices":[],"usage":{"prompt_tokens":9,"completion_tokens":5,' + details + "}}"

    (last,) = await _answer(_sse(STOP, usage, DONE))

    assert isinstance(last, Finished)
    assert last.usage is not None
    assert last.usage.counted_by_gateway is counted


# Ayrıntılar LiteLLM v1.113.1'in gerçekten gönderdikleridir, sahte bir sağlayıcıyla ölçtüm.
@pytest.mark.parametrize(
    ("details", "reasoning"),
    [
        pytest.param('{"reasoning_tokens":64}', 64, id="dusundu"),
        pytest.param('{"reasoning_tokens":0}', 0, id="dusunmedi"),
        pytest.param('{"reasoning_tokens":64,"text_tokens":36}', 64, id="ikisi-de-dolu"),
        # Sağlayıcı bildirmediyse LiteLLM 0 yazar ve yanına text_tokens ekler.
        pytest.param('{"reasoning_tokens":0,"text_tokens":100}', None, id="litellm-ekledi"),
        pytest.param('{"reasoning_tokens":null}', None, id="bos"),
        pytest.param("null", None, id="ayrinti-yok"),
    ],
)
async def test_dusunme_tokenlari_bildirilmediyse_sifir_degil_bostur(
    details: str, reasoning: int | None
) -> None:
    usage = (
        '{"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":100,'
        f'"completion_tokens_details":{details}}}}}'
    )

    (last,) = await _answer(_sse(STOP, usage, DONE))

    assert isinstance(last, Finished)
    assert last.usage is not None
    assert (last.usage.output_tokens, last.usage.reasoning_tokens) == (100, reasoning)


async def test_token_sayisi_gelmezse_bos_kalir() -> None:
    assert await _answer(_sse(MER, STOP, DONE)) == [TextChunk("Mer"), Finished("stop", None)]


@pytest.mark.parametrize(
    ("sent", "expected"),
    [("length", "length"), ("content_filter", "content_filter"), ("tool_calls", "stop")],
)
async def test_bitis_nedeni_sozlesmedeki_degerlere_cevrilir(sent: str, expected: str) -> None:
    (finished,) = await _answer(_sse(STOP.replace("stop", sent), DONE))

    assert isinstance(finished, Finished)
    assert finished.reason == expected


async def test_parcalarin_bolundugu_yer_sonucu_degistirmez() -> None:
    # Ağ, satırları ve çok baytlı harfleri herhangi bir yerden bölebilir.
    body = b": ping\r\n\r\n" + _sse(MER.replace("Mer", "ğü"), STOP, USAGE, DONE)

    parts = await _answer(*[body[i : i + 1] for i in range(len(body))])

    assert parts == [
        TextChunk("ğü"),
        Finished("stop", TokenUsage(9, 22, counted_by_gateway=True)),
    ]


async def test_metindeki_ozel_satir_ayraci_satiri_bolmez() -> None:
    # U+2028 ve U+0085 JSON içinde olduğu gibi geçebilir, SSE'de satır sonu sayılmaz.
    text = f"a{chr(0x2028)}b{chr(0x85)}c"

    parts = await _answer(_sse(MER.replace("Mer", text), STOP, DONE))

    assert parts[0] == TextChunk(text)


@pytest.mark.parametrize(
    ("parts", "reason"),
    [
        # LiteLLM yarıda kopan cevaptan sonra da [DONE] gönderir.
        ([_sse(MER, BROKEN, DONE)], "stream_error"),
        ([_sse(MER, STOP, BROKEN, DONE)], "stream_error"),
        ([_sse(MER, DONE)], "unfinished"),
        ([_sse(MER)], "unfinished"),
        ([_sse(MER, "{bozuk")], "invalid_chunk"),
        ([_sse(MER), httpx2.ReadError("gizli metin")], "ReadError"),
        ([_sse(MER), httpx2.ReadTimeout("gizli metin")], "ReadTimeout"),
    ],
)
async def test_yarida_kalan_cevap_tamamlanmis_sayilmaz(
    parts: list[bytes | Exception], reason: str
) -> None:
    received: list[StreamPart] = []

    async def _collect() -> None:
        async with aclosing(
            FakeLiteLLM(m=Body(*parts)).gateway().stream("m", "", [], 1, None)
        ) as stream:
            async for part in stream:
                received.append(part)

    with pytest.raises(ProviderError) as error:
        await _collect()

    assert received == [TextChunk("Mer")]
    assert (error.value.kind, error.value.reason) == ("interrupted", reason)


@pytest.mark.parametrize(
    ("answer", "kind", "reason"),
    [
        (400, "rejected", "400"),
        (413, "rejected", "413"),
        (422, "rejected", "422"),
        (401, "key_rejected", "401"),
        (402, "key_rejected", "402"),
        (403, "model_refused", "403"),
        (404, "model_refused", "404"),
        (429, "transient", "429"),
        (500, "transient", "500"),
        (502, "transient", "502"),
        (503, "transient", "503"),
        # Süre dolduysa sağlayıcı işi yapmış ve ücret yazmış olabilir.
        (408, "interrupted", "408"),
        (504, "interrupted", "504"),
        (httpx2.ReadTimeout("gizli metin"), "interrupted", "ReadTimeout"),
        (httpx2.ReadError("gizli metin"), "interrupted", "ReadError"),
        (httpx2.RemoteProtocolError("gizli metin"), "interrupted", "RemoteProtocolError"),
        # Bağlantı hiç kurulmadıysa istek gitmemiştir.
        (httpx2.ConnectError("gizli metin"), "transient", "ConnectError"),
        (httpx2.ConnectTimeout("gizli metin"), "transient", "ConnectTimeout"),
    ],
)
async def test_hic_baslamayan_cevap_hatadir_ve_metni_tasinmaz(
    answer: int | Exception, kind: str, reason: str
) -> None:
    with pytest.raises(ProviderError) as error:
        await _read(FakeLiteLLM(m=answer).gateway())

    assert (error.value.kind, error.value.reason) == (kind, reason)
    assert "gizli" not in str(error.value)


@pytest.mark.parametrize(
    ("answer", "billed"),
    [(400, False), (409, False), (413, False), (429, False), (418, True), (408, True), (500, True)],
)
async def test_islenmeden_reddedilen_istek_ucretsiz_sayilir(answer: int, billed: bool) -> None:
    with pytest.raises(ProviderError) as error:
        await _read(FakeLiteLLM(m=answer).gateway())

    assert error.value.may_be_billed is billed


# 26 Aralık 2026'da LiteLLM 1.114.2'den aldım.
UNKNOWN = (
    "litellm.BadRequestError: You passed in model=m. There are no healthy deployments for this "
    "model\n\nLiteLLM: model group 'm' failed with the error above. No fallback was attempted."
)
REACHED = {"x-litellm-model-id": "abc"}


@pytest.mark.parametrize(
    ("status", "headers", "message", "kind"),
    [
        (400, {}, UNKNOWN, "model_refused"),
        # Kalan durumlarda istek bir sağlayıcıya gitmiş olabilir ya da neden başkadır.
        (400, REACHED, UNKNOWN, "rejected"),
        (400, {}, UNKNOWN.replace("model=m.", "model=baska."), "rejected"),
        (400, {}, "Invalid prompt", "rejected"),
        (422, {}, UNKNOWN, "rejected"),
    ],
)
async def test_yanlis_model_adi_reddedilen_istekten_ayrilir(
    status: int, headers: dict[str, str], message: str, kind: str
) -> None:
    answer = httpx2.Response(status, headers=headers, json={"error": {"message": message}})
    gateway = LiteLLMGateway("http://l", "sk", transport=httpx2.MockTransport(lambda _: answer))

    with pytest.raises(ProviderError) as error:
        await _read(gateway)

    assert (error.value.kind, error.value.may_be_billed) == (kind, False)
    assert "You passed" not in str(error.value)


async def test_nedeni_okunamayan_400_red_sayilir() -> None:
    body = Body(UNKNOWN[:20].encode(), httpx2.ReadError("koptu"))
    answer = httpx2.Response(400, stream=body)
    gateway = LiteLLMGateway("http://l", "sk", transport=httpx2.MockTransport(lambda _: answer))

    with pytest.raises(ProviderError) as error:
        await _read(gateway)

    assert (error.value.kind, error.value.reason) == ("rejected", "400")


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        # LiteLLM akıştaki reddi 500 diye iletiyor, sağlayıcının kodu yanındaki alanda.
        ({"code": "500", "provider_specific_fields": {"code": "invalid_prompt"}}, "rejected"),
        ({"code": "400"}, "rejected"),
        ({"code": "yeni_bir_kural"}, "rejected"),
        ({"code": "500"}, "interrupted"),
        ({"code": "429", "provider_specific_fields": None}, "interrupted"),
        ({"code": "500", "provider_specific_fields": {"code": "server_error"}}, "interrupted"),
        ({"message": "gizli"}, "interrupted"),
        ("gizli", "interrupted"),
    ],
)
async def test_akistaki_red_diger_hatalardan_ayrilir(error: object, kind: str) -> None:
    empty = '{"choices":[{"index":0,"delta":{"content":"","role":"assistant"}}]}'
    body = Body(_sse(empty, json.dumps({"error": error}), DONE))

    with pytest.raises(ProviderError) as raised:
        await _read(FakeLiteLLM(m=body).gateway())

    assert raised.value.kind == kind


async def test_reddedilen_anahtarla_istek_yinelenmez() -> None:
    # LiteLLM 401'den sonra modeli 5 saniye dinlendirir. İkinci istek 429 alır ve asıl hatayı örter.
    litellm = FakeLiteLLM(m=401)

    with pytest.raises(ProviderError):
        await _read(litellm.gateway())

    assert len(litellm.requests) == 1


async def test_bozuk_model_digerlerinin_devresini_acmaz() -> None:
    litellm = FakeLiteLLM(bozuk=httpx2.ReadTimeout("sustu"), saglam=Body(_sse(STOP, DONE)))
    gateway = litellm.gateway()
    for _ in range(6):
        with pytest.raises(ProviderError) as error:
            await _read(gateway, "bozuk")

    assert (error.value.kind, error.value.reason) == ("circuit_open", "circuit_open")
    assert await _read(gateway, "saglam") == [Finished("stop", None)]
    # Beşinci hatadan sonra devre açıldı, altıncı istek LiteLLM'e gitmedi.
    assert len(litellm.requests) == 5 + 1


async def test_hizli_hatalar_saglam_hesabi_kapatmaz() -> None:
    """İki hesaptan biri hemen 503 veriyor, diğeri yavaş ama sağlam.

    503'ler devreyi açsaydı sağlam hesaba gidecek istekler de LiteLLM'e hiç ulaşmadan dönerdi.
    """
    total, sent = 100, 0

    async def _two_accounts(_: httpx2.Request) -> httpx2.Response:
        nonlocal sent
        sent += 1
        if sent % 2:
            return httpx2.Response(503)
        await asyncio.sleep(0.02)
        return httpx2.Response(200, stream=Body(_sse(MER, STOP, DONE)))

    transport = httpx2.MockTransport(_two_accounts)
    gateway = LiteLLMGateway("http://litellm:4000", "sk-test", transport=transport)
    slots = asyncio.Semaphore(20)

    async def _ask() -> str:
        async with slots:
            try:
                await _read(gateway)
            except ProviderError as error:
                return error.reason
            return "cevap"

    results = await asyncio.gather(*[_ask() for _ in range(total)])

    assert sent == total
    assert (results.count("cevap"), results.count("503")) == (50, 50)


async def test_yarida_birakilan_akisin_baglantisi_kapanir() -> None:
    body = Body(_sse(MER), _sse(HABA))
    async with aclosing(FakeLiteLLM(m=body).gateway().stream("m", "", [], 1, None)) as stream:
        assert await anext(stream) == TextChunk("Mer")

    assert body.closed


async def test_susan_model_sure_sinirinda_birakilir() -> None:
    async def _never_answer(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await asyncio.sleep(5)
        writer.close()

    server = await asyncio.start_server(_never_answer, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    gateway = LiteLLMGateway(f"http://127.0.0.1:{port}", "sk-test", silence_timeout=0.1)

    with pytest.raises(ProviderError):
        async with asyncio.timeout(2):
            await _read(gateway)
    await gateway.aclose()
    server.close()
