"""İzleme (OpenTelemetry): her isteğe bir iz açar, izleri, log'ları ve ölçümleri gönderir.

Bir iz (trace), bir isteğin servisler arasındaki yolculuğudur. Her adım bir span'dir.
İstek W3C traceparent başlığıyla gelirse servis o izi sürdürür, gelmezse yeni bir iz
başlatır. Başlığı ilk isteğe gateway (Traefik) ekler (contracts/openapi/README.md).

Kullanım (servisin main.py dosyasında, configure_logging'den ve uygulama kurulduktan
sonra bir kez):

    configure_telemetry(app, service="chat", settings=settings)

İzlere ve log'lara mesaj içeriği ve kişisel veri girmez (libs/platform/README.md,
İzleme verisi kuralı).
"""

import logging

from fastapi import FastAPI
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.metrics import NoOpMeterProvider
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor, LogRecordExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter

from codit_platform.config import PlatformSettings
from codit_platform.log import RedactSensitiveFields

# Docker ve Traefik /health'e sık sık bakar, /ready de bir kontrol ucudur. Bunlar izlenseydi
# izler dolardı.
_EXCLUDED_URLS = "/health,/ready,/status"

# Göndericinin kendi kullandığı logger'lar. İzleme kapalıyken gönderici "gönderemedim"
# diye uyarı yazar. Bu uyarılar OTLP ile gönderilmeye çalışılsaydı her başarısız
# denemede yeni bir uyarı doğardı. Bu satırlar yalnızca terminale yazılır.
_OWN_LOGGERS = ("opentelemetry", "urllib3")


def _otlp_url(settings: PlatformSettings, path: str) -> str | None:
    endpoint = settings.otel_exporter_otlp_endpoint
    if endpoint is None:
        return None
    return f"{str(endpoint).rstrip('/')}{path}"


def span_exporter(settings: PlatformSettings) -> SpanExporter | None:
    """İzleri gönderecek nesneyi kurar. Adres verilmemişse izler hiçbir yere gitmez.

    Adres yokken de izin kimliği üretilir ve log'a yazılır, yalnızca dışarı gönderilmez.
    Böylece testler ve izleme kapalıyken çalışan servis hata satırı basmaz.
    """
    url = _otlp_url(settings, "/v1/traces")
    return None if url is None else OTLPSpanExporter(endpoint=url)


def log_exporter(settings: PlatformSettings) -> LogRecordExporter | None:
    """Log satırlarını Loki'ye gönderecek nesneyi kurar. Adres yoksa None döner."""
    url = _otlp_url(settings, "/v1/logs")
    return None if url is None else OTLPLogExporter(endpoint=url)


def metric_exporter(settings: PlatformSettings) -> OTLPMetricExporter | None:
    """Ölçümleri Prometheus'a gönderecek nesneyi kurar. Adres yoksa None döner."""
    url = _otlp_url(settings, "/v1/metrics")
    return None if url is None else OTLPMetricExporter(endpoint=url)


class _SkipOwnLoggers(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not record.name.startswith(_OWN_LOGGERS)


def otlp_log_handler(provider: LoggerProvider) -> logging.Handler:
    """Log satırlarını OTLP ile gönderen handler.

    Satırın extra alanları OTLP kaydının alanları olur. Gizleme filtresi bu yüzden bu
    handler'a da takılır. İstek içinde yazılan satır izin kimliğini kendiliğinden taşır.
    """
    handler = LoggingHandler(logger_provider=provider)
    handler.addFilter(_SkipOwnLoggers())
    handler.addFilter(RedactSensitiveFields())
    return handler


def configure_telemetry(
    app: FastAPI | None, service: str, settings: PlatformSettings
) -> TracerProvider:
    """İzlemeyi kurar, FastAPI uygulamasını ona bağlar ve log'ları OTLP'ye de yönlendirir.

    Worker gibi HTTP'si olmayan bir süreç app yerine None verir.

    İzler ve log'lar toplu halde, arka planda gönderilir, isteği bekletmez. Servis
    kapanırken bekleyenler gönderilir (sağlayıcılar bunu kendiliğinden yapar).
    Log satırları terminale (JSON) yazılmaya devam eder.
    """
    resource = Resource.create({SERVICE_NAME: service})
    provider = TracerProvider(resource=resource)
    exporter = span_exporter(settings)
    if exporter is not None:
        provider.add_span_processor(BatchSpanProcessor(exporter))

    # Genel sağlayıcı olarak da kaydediyorum. Kodun başka bir yerinde açılan
    # adımlar (trace.get_tracer) da aynı ize bağlanır.
    trace.set_tracer_provider(provider)

    # exclude_spans: akan cevabın her parçası (send) ve isteğin her okuması (receive)
    # için ayrı bir adım açılmaz. Uzun bir cevapta bunlar binlerce olurdu.
    if app is not None:
        FastAPIInstrumentor.instrument_app(
            app,
            tracer_provider=provider,
            excluded_urls=_EXCLUDED_URLS,
            exclude_spans=["receive", "send"],
            # Hazır HTTP ölçümü istemcinin yazdığı Host başlığını etiket yapıyor. Rastgele Host
            # gönderen biri ölçüm deposunu doldurabilirdi.
            meter_provider=NoOpMeterProvider(),
        )

    logs = log_exporter(settings)
    if logs is not None:
        logger_provider = LoggerProvider(resource=resource)
        logger_provider.add_log_record_processor(BatchLogRecordProcessor(logs))
        logging.getLogger().addHandler(otlp_log_handler(logger_provider))

    measured = metric_exporter(settings)
    if measured is not None:
        # Değerler dakikada bir gider (codit_platform.gauges).
        reader = PeriodicExportingMetricReader(measured, export_interval_millis=60_000)
        metrics.set_meter_provider(MeterProvider([reader], resource=resource))
    return provider


def current_trace_id() -> str | None:
    """Şu anki isteğin izin kimliği: 32 küçük harfli onaltılık karakter.

    Hata cevabı (Problem Details) ve olay zarfı bu değeri taşır. İstek dışında None döner.
    """
    context = trace.get_current_span().get_span_context()
    if not context.is_valid:
        return None
    return format(context.trace_id, "032x")
