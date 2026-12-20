"""Ölçümler: son değer, başarılı turlar ve giden kutusu."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform import worker
from codit_platform.cleanup import clean_up
from codit_platform.config import PlatformSettings
from codit_platform.db import NAMING_CONVENTION, create_engine
from codit_platform.gauges import LatestGauge
from codit_platform.outbox import outbox_table, write_event
from codit_platform.outbox_gauges import read_outbox
from codit_platform.telemetry import configure_telemetry, metric_exporter
from codit_platform.worker import run_every
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry import metrics
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader, NumberDataPoint
from sqlalchemy import MetaData, func, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

metadata = MetaData(naming_convention=NAMING_CONVENTION)
outbox = outbox_table(metadata)


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


class Meter:
    """Gönderilecek ölçümleri bellekte toplar."""

    def __init__(self) -> None:
        self._reader = InMemoryMetricReader()
        self._provider = MeterProvider([self._reader], shutdown_on_exit=False)

    def gauge(self, name: str, max_age: float | None = None) -> LatestGauge:
        meter = self._provider.get_meter("test")
        return LatestGauge(name, unit="1", description="", max_age=max_age, meter=meter)

    def read(self) -> dict[tuple[str, ...], float]:
        data = self._reader.get_metrics_data()
        if data is None:
            return {}
        return {
            (metric.name, *(str(value) for value in (point.attributes or {}).values())): point.value
            for resource in data.resource_metrics
            for scope in resource.scope_metrics
            for metric in scope.metrics
            for point in metric.data.data_points
            if isinstance(point, NumberDataPoint)
        }


def test_eskiyen_deger_gonderilmez(monkeypatch: pytest.MonkeyPatch) -> None:
    meter, now = Meter(), 100.0
    monkeypatch.setattr("codit_platform.gauges.time.monotonic", lambda: now)
    short, kept = meter.gauge("short", max_age=90), meter.gauge("kept")
    short.set(3, {"state": "waiting"})
    kept.set(1)
    assert meter.read() == {("short", "waiting"): 3, ("kept",): 1}
    # Aynı etiketin yeni değeri eskisinin yerine geçer.
    short.set(4, {"state": "waiting"})
    assert meter.read()["short", "waiting"] == 4

    now = 191.0
    assert meter.read() == {("kept",): 1}


@pytest.mark.anyio
async def test_yalnizca_basarili_tur_sayilir(monkeypatch: pytest.MonkeyPatch) -> None:
    succeeded: list[str] = []
    monkeypatch.setattr(worker, "task_succeeded", succeeded.append)

    async def broken() -> int:
        raise RuntimeError

    async def empty() -> int:
        return 0

    async def turn(name: str, steps: dict[str, Any]) -> None:
        stop = asyncio.Event()

        async def job() -> object:
            try:
                return await clean_up(steps, stop)
            finally:
                stop.set()

        await run_every(60, job, stop, name=name)

    await turn("temiz", {"a": empty})
    # Temizlik adımının hatası turu durdurmaz, ama tur başarılı da sayılmaz.
    await turn("bozuk", {"a": broken, "b": empty})

    assert succeeded == ["temiz"]


@pytest.mark.anyio
async def test_giden_kutusu_olculur(engine: AsyncEngine) -> None:
    meter = Meter()
    found = {"events": meter.gauge("events"), "delay": meter.gauge("delay")}
    await read_outbox(engine, outbox, **found)
    assert meter.read() == {("events", "waiting"): 0, ("events", "held"): 0, ("delay",): 0}

    async def write(**values: Any) -> None:
        async with AsyncSession(engine) as session, session.begin():
            event_id = await write_event(
                session, outbox, event_type="a.b", event_version=1, payload={}
            )
            await session.execute(update(outbox).where(outbox.c.id == event_id).values(**values))

    def ago(minutes: int) -> Any:
        return func.now() - text(f"interval '{minutes} minutes'")

    # Gönderilmiş olay sayılmaz.
    await write(created_at=ago(90), published_at=func.now())
    # Servisin beklettiği olay gecikmiş değildir, bekleme bitince gecikme o andan başlar.
    await write(created_at=ago(60), next_attempt_at=ago(-10))
    await write(created_at=ago(60), next_attempt_at=ago(2))
    await read_outbox(engine, outbox, **found)
    values = meter.read()
    assert (values["events", "waiting"], values["events", "held"]) == (1, 1)
    assert values["delay",] == pytest.approx(120, abs=30)

    # Gidemeyen olay yeniden denenmeyi beklerken de gecikmiştir.
    await write(created_at=ago(30), attempts=4, next_attempt_at=ago(-1))
    await read_outbox(engine, outbox, **found)
    values = meter.read()
    assert (values["events", "waiting"], values["events", "held"]) == (2, 1)
    assert values["delay",] == pytest.approx(1800, abs=30)


def test_olcumler_yalnizca_adres_varsa_gonderilir() -> None:
    def settings(endpoint: str | None) -> PlatformSettings:
        return PlatformSettings(_env_file=None, otel_exporter_otlp_endpoint=endpoint)

    assert metric_exporter(settings(None)) is None
    exporter = metric_exporter(settings("http://otel-lgtm:4318"))
    assert exporter is not None
    assert exporter._endpoint == "http://otel-lgtm:4318/v1/metrics"


def test_gelen_istek_olcum_acmaz(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hazır HTTP ölçümü istemcinin yazdığı Host başlığını etiket yapar, seri sayısı sınırsızdır."""
    reader = InMemoryMetricReader()
    provider = MeterProvider([reader], shutdown_on_exit=False)
    monkeypatch.setattr(metrics, "get_meter_provider", lambda: provider)
    app = FastAPI()
    configure_telemetry(app, service="chat", settings=PlatformSettings(_env_file=None))
    TestClient(app).get("/yok", headers={"host": "rastgele.example"})

    assert reader.get_metrics_data() is None
