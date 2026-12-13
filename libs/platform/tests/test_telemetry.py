import json
import logging
from collections.abc import AsyncIterator, Iterator

import pytest
from codit_platform.config import PlatformSettings
from codit_platform.log import configure_logging
from codit_platform.telemetry import configure_telemetry, current_trace_id, span_exporter
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

# W3C Trace Context biçiminde, dışarıdan gelmiş gibi bir iz başlığı.
INCOMING_TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
INCOMING_TRACEPARENT = f"00-{INCOMING_TRACE_ID}-00f067aa0ba902b7-01"


def _settings(endpoint: str | None = None) -> PlatformSettings:
    # _env_file=None: testin sonucu yereldeki .env dosyasına bağlı olmasın.
    return PlatformSettings(_env_file=None, otel_exporter_otlp_endpoint=endpoint)


def _app() -> FastAPI:
    app = FastAPI()
    logger = logging.getLogger("chat_service.test")

    @app.get("/v1/ping")
    def ping() -> dict[str, str | None]:
        logger.info("ping.received")
        return {"trace_id": current_trace_id()}

    @app.get("/ready")
    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/stream")
    def stream() -> StreamingResponse:
        async def chunks() -> AsyncIterator[str]:
            for i in range(5):
                yield f"data: {i}\n\n"

        return StreamingResponse(chunks(), media_type="text/event-stream")

    return app


@pytest.fixture
def traced() -> Iterator[tuple[TestClient, InMemorySpanExporter]]:
    """İzlemesi açık bir uygulama. Biten izler bellekte toplanır."""
    app = _app()
    provider = configure_telemetry(app, service="chat", settings=_settings())
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    yield TestClient(app), exporter
    provider.shutdown()


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """configure_logging kök logger'ı değiştirir. Her testten sonra eski haline döner."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers = handlers
    root.setLevel(level)


def _server_spans(exporter: InMemorySpanExporter) -> list[ReadableSpan]:
    return [s for s in exporter.get_finished_spans() if s.kind.name == "SERVER"]


def test_her_istek_icin_bir_iz_acilir(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    client, exporter = traced

    client.get("/v1/ping")

    (span,) = _server_spans(exporter)
    assert span.attributes is not None
    assert span.attributes["http.route"] == "/v1/ping"
    assert span.resource.attributes["service.name"] == "chat"


def test_disaridan_gelen_traceparent_surdurulur(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    client, exporter = traced

    response = client.get("/v1/ping", headers={"traceparent": INCOMING_TRACEPARENT})

    (span,) = _server_spans(exporter)
    assert format(span.context.trace_id, "032x") == INCOMING_TRACE_ID
    assert response.json()["trace_id"] == INCOMING_TRACE_ID


def test_traceparent_yoksa_yeni_iz_baslar(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    client, exporter = traced

    response = client.get("/v1/ping")

    (span,) = _server_spans(exporter)
    trace_id = response.json()["trace_id"]
    assert trace_id == format(span.context.trace_id, "032x")
    assert len(trace_id) == 32


@pytest.mark.parametrize("path", ["/health", "/ready"])
def test_saglik_uclari_izlenmez(traced: tuple[TestClient, InMemorySpanExporter], path: str) -> None:
    client, exporter = traced

    assert client.get(path).status_code == 200

    assert exporter.get_finished_spans() == ()


def test_akan_cevabin_her_parcasi_icin_ayri_iz_acilmaz(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    client, exporter = traced

    client.get("/v1/stream")

    # Uzun bir cevap binlerce parça olabilir. Her parça için ayrı bir adım (span)
    # açılsaydı izler okunamaz hale gelirdi. Yalnızca isteğin kendisi kalır.
    assert len(exporter.get_finished_spans()) == 1


def test_istek_icindeki_log_satiri_izin_kimligini_tasir(
    traced: tuple[TestClient, InMemorySpanExporter],
    capsys: pytest.CaptureFixture[str],
) -> None:
    client, exporter = traced
    configure_logging(service="chat", level="INFO")

    client.get("/v1/ping")

    lines = [json.loads(line) for line in capsys.readouterr().err.strip().splitlines()]
    (entry,) = [e for e in lines if e["event"] == "ping.received"]
    (span,) = _server_spans(exporter)
    assert entry["trace_id"] == format(span.context.trace_id, "032x")
    assert entry["span_id"] == format(span.context.span_id, "016x")


def test_istek_disinda_izin_kimligi_yoktur() -> None:
    assert current_trace_id() is None


def test_adres_yoksa_iz_disari_gonderilmez() -> None:
    assert span_exporter(_settings()) is None


def test_adres_varsa_iz_otlp_ile_gonderilir() -> None:
    exporter = span_exporter(_settings("http://otel-lgtm:4318"))

    assert isinstance(exporter, OTLPSpanExporter)


def test_uygulamasi_olmayan_surec_de_izlemeyi_kurabilir() -> None:
    # Worker gibi HTTP'si olmayan bir süreç de adımlarını servisin adıyla izler.
    provider = configure_telemetry(None, service="chat-worker", settings=_settings())
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    with provider.get_tracer("test").start_as_current_span("outbox.publish"):
        pass

    (span,) = exporter.get_finished_spans()
    assert span.resource.attributes["service.name"] == "chat-worker"
    provider.shutdown()
