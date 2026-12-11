"""Log satırlarının OpenTelemetry (OTLP) ile Loki'ye gönderilmesi."""

import logging
from collections.abc import Iterator

import pytest
from codit_platform.config import PlatformSettings
from codit_platform.log import HIDDEN
from codit_platform.telemetry import log_exporter, otlp_log_handler
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.sdk.logs import LoggerProvider, ReadableLogRecord
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.trace import TracerProvider


def _settings(endpoint: str | None = None) -> PlatformSettings:
    # _env_file=None: testin sonucu yereldeki .env dosyasına bağlı olmasın.
    return PlatformSettings(_env_file=None, otel_exporter_otlp_endpoint=endpoint)


@pytest.fixture
def exported() -> Iterator[InMemoryLogRecordExporter]:
    """OTLP handler'ı bağlı bir logger. Gönderilen kayıtlar bellekte toplanır."""
    exporter = InMemoryLogRecordExporter()
    provider = LoggerProvider()
    provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
    handler = otlp_log_handler(provider)
    root = logging.getLogger()
    root.addHandler(handler)
    level = root.level
    root.setLevel(logging.INFO)
    yield exporter
    root.removeHandler(handler)
    root.setLevel(level)
    provider.shutdown()


def _records(exporter: InMemoryLogRecordExporter) -> list[ReadableLogRecord]:
    return list(exporter.get_finished_logs())


def test_log_satiri_otlp_ile_gonderilir(exported: InMemoryLogRecordExporter) -> None:
    logging.getLogger("chat_service.test").info("message.received", extra={"seq": 3})

    (record,) = _records(exported)
    assert record.log_record.body == "message.received"
    assert record.log_record.attributes is not None
    assert record.log_record.attributes["seq"] == 3


@pytest.mark.parametrize("key", ["content", "email", "ip", "token"])
def test_kisisel_veri_otlp_yolunda_da_gizlenir(
    exported: InMemoryLogRecordExporter, key: str
) -> None:
    logging.getLogger("chat_service.test").info("message.received", extra={key: "gizli bilgi"})

    (record,) = _records(exported)
    assert record.log_record.attributes is not None
    assert record.log_record.attributes[key] == HIDDEN


def test_istek_icindeki_log_izin_kimligini_tasir(exported: InMemoryLogRecordExporter) -> None:
    tracer = TracerProvider().get_tracer("test")

    with tracer.start_as_current_span("istek") as span:
        logging.getLogger("chat_service.test").info("message.received")

    (record,) = _records(exported)
    assert record.log_record.trace_id == span.get_span_context().trace_id
    assert trace.get_current_span().get_span_context().is_valid is False


def test_gondericinin_kendi_log_lari_otlp_ile_gonderilmez(
    exported: InMemoryLogRecordExporter,
) -> None:
    # İzleme kapalıyken gönderici "gönderemedim" diye uyarı yazar. Bu uyarı da OTLP ile
    # gönderilmeye çalışılsaydı her denemede yeni bir uyarı doğardı.
    logging.getLogger("opentelemetry.exporter.otlp").warning("export.failed")
    logging.getLogger("urllib3.connectionpool").warning("retrying")

    assert _records(exported) == []


def test_adres_yoksa_log_disari_gonderilmez() -> None:
    assert log_exporter(_settings()) is None


def test_adres_varsa_log_otlp_ile_gonderilir() -> None:
    assert isinstance(log_exporter(_settings("http://otel-lgtm:4318")), OTLPLogExporter)
