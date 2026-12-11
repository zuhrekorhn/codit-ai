"""İzleme (OpenTelemetry): her isteğe bir iz açar ve izin kimliğini (trace_id) taşır.

Bir iz (trace), bir isteğin servisler arasındaki yolculuğudur. Her adım bir span'dir.
İstek W3C traceparent başlığıyla gelirse servis o izi sürdürür, gelmezse yeni bir iz
başlatır. Başlığı ilk isteğe gateway (Traefik) ekler (contracts/openapi/README.md, §6).

Kullanım (servisin main.py dosyasında, uygulama kurulduktan sonra bir kez):

    configure_telemetry(app, service="chat", settings=settings)

İzlere mesaj içeriği ve kişisel veri girmez (libs/platform/README.md, İzleme verisi kuralı).
"""

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter

from codit_platform.config import PlatformSettings

# Docker ve Traefik /health'e sık sık bakar. Bu kontroller izlenseydi izler dolardı.
_EXCLUDED_URLS = "/health"


def span_exporter(settings: PlatformSettings) -> SpanExporter | None:
    """İzleri gönderecek nesneyi kurar. Adres verilmemişse izler hiçbir yere gitmez.

    Adres yokken de izin kimliği üretilir ve log'a yazılır, yalnızca dışarı gönderilmez.
    Böylece testler ve izleme kapalıyken çalışan servis hata satırı basmaz.
    """
    endpoint = settings.otel_exporter_otlp_endpoint
    if endpoint is None:
        return None
    return OTLPSpanExporter(endpoint=f"{str(endpoint).rstrip('/')}/v1/traces")


def configure_telemetry(app: FastAPI, service: str, settings: PlatformSettings) -> TracerProvider:
    """İzlemeyi kurar ve FastAPI uygulamasını ona bağlar.

    İzler toplu halde, arka planda gönderilir, isteği bekletmez. Servis kapanırken
    bekleyen izler gönderilir (TracerProvider bunu kendiliğinden yapar).
    """
    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: service}))
    exporter = span_exporter(settings)
    if exporter is not None:
        provider.add_span_processor(BatchSpanProcessor(exporter))

    # Genel sağlayıcı olarak da kaydediyorum. Kodun başka bir yerinde açılan
    # adımlar (trace.get_tracer) da aynı ize bağlanır.
    trace.set_tracer_provider(provider)

    # exclude_spans: akan cevabın her parçası (send) ve isteğin her okuması (receive)
    # için ayrı bir adım açılmaz. Uzun bir cevapta bunlar binlerce olurdu.
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
        excluded_urls=_EXCLUDED_URLS,
        exclude_spans=["receive", "send"],
    )
    return provider


def current_trace_id() -> str | None:
    """Şu anki isteğin izin kimliği: 32 küçük harfli onaltılık karakter.

    Hata cevabı (Problem Details) ve olay zarfı bu değeri taşır. İstek dışında None döner.
    """
    context = trace.get_current_span().get_span_context()
    if not context.is_valid:
        return None
    return format(context.trace_id, "032x")
