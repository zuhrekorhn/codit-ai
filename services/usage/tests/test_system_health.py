"""Sistem sağlığı kuralları: cevaplardan durum nasıl çıkar? Dış dünya yok."""

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest

from usage_service.domain.system_health import (
    CONSUMERS,
    SERVICES,
    Answers,
    HealthStatus,
    Outbox,
    QueueCounts,
    ServiceReport,
    SystemHealth,
    judge,
)

NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)
EMPTY = Outbox(waiting=0, held=0, oldest_delay_seconds=0)
FINE = ServiceReport(database="ok", redis="ok", outbox=EMPTY)
QUEUES = {spec.worker_queue: QueueCounts(messages=0, consumers=1) for spec in SERVICES} | {
    f"{name}.events.dlq": QueueCounts(messages=0, consumers=0) for name in CONSUMERS
}


def _judge(
    services: Mapping[str, ServiceReport | None] | None = None,
    queues: Mapping[str, QueueCounts] | None = QUEUES,
) -> SystemHealth:
    reports = {spec.name: FINE for spec in SERVICES} | dict(services or {})
    return judge(Answers(services=reports, queues=queues, litellm="ok", keycloak="ok"), NOW)


def _statuses(health: SystemHealth) -> dict[str, HealthStatus]:
    found: dict[str, HealthStatus] = {s.name: s.status for s in health.services}
    found |= {worker.name: worker.status for worker in health.workers}
    found |= {part.name: part.status for part in health.dependencies}
    return found | {f"{queue.service}.events": queue.status for queue in health.queues}


def _problems(health: SystemHealth) -> dict[str, HealthStatus]:
    return {name: status for name, status in _statuses(health).items() if status != "ok"}


def test_her_sey_calisiyorsa_sorun_yok() -> None:
    health = _judge()

    assert _problems(health) == {}
    assert len(_statuses(health)) == 6 + 6 + 5 + 4


def test_cevap_vermeyen_servis_otekileri_etkilemez() -> None:
    health = _judge({"billing": None})

    assert _problems(health) == {"billing": "unreachable"}
    (billing,) = (service for service in health.services if service.name == "billing")
    assert (billing.database, billing.redis, billing.outbox) == ("unknown", None, None)


def test_dinleyeni_olmayan_kuyrugun_workeri_kapalidir() -> None:
    health = _judge(queues=QUEUES | {"account-worker.alive": QueueCounts(0, 0)})

    assert _problems(health) == {"account-worker": "unreachable"}


def test_rabbitmq_okunamazsa_workerlar_kapali_degil_bilinmiyor() -> None:
    health = _judge(queues=None)

    assert {worker.status for worker in health.workers} == {"unknown"}
    assert {(q.status, q.waiting, q.dead_lettered) for q in health.queues} == {
        ("unknown", None, None)
    }
    assert _statuses(health)["rabbitmq"] == "unreachable"


def test_islenemeyen_tek_olay_bile_sorundur() -> None:
    health = _judge(queues=QUEUES | {"billing.events.dlq": QueueCounts(1, 0)})

    assert _problems(health) == {"billing.events": "degraded"}


@pytest.mark.parametrize(
    "outbox",
    [None, Outbox(waiting=1, held=0, oldest_delay_seconds=300)],
    ids=["okunamadi", "bes_dakikadir_bekliyor"],
)
def test_giden_kutusu_sorunluysa_servis_sorunludur(outbox: Outbox | None) -> None:
    chat = ServiceReport(database="ok", redis="ok", outbox=outbox)

    assert _problems(_judge({"chat": chat})) == {"chat": "degraded"}


def test_kutusu_olmayan_servis_bu_yuzden_sorunlu_sayilmaz() -> None:
    health = _judge({"usage": ServiceReport(database="ok")})

    assert _problems(health) == {}
    assert [s.name for s in health.services if not s.publishes_events] == ["billing", "usage"]


def test_ortak_parcanin_durumu_servislerin_gordugunden_cikar() -> None:
    broken = ServiceReport(database="unreachable", redis="ok", outbox=None)
    everyone: dict[str, ServiceReport | None] = {spec.name: broken for spec in SERVICES}
    nobody: dict[str, ServiceReport | None] = {spec.name: None for spec in SERVICES}

    assert _statuses(_judge({"model": broken}))["postgresql"] == "degraded"
    assert _statuses(_judge(everyone))["postgresql"] == "unreachable"
    assert _statuses(_judge(nobody))["postgresql"] == "unknown"
    assert _statuses(_judge(nobody))["redis"] == "unknown"


def test_bakilan_kuyruklar_gercek_duzende_var() -> None:
    file = Path(__file__).resolve().parents[3] / "infra" / "rabbitmq" / "definitions.json"
    queues = {queue["name"] for queue in json.loads(file.read_text(encoding="utf-8"))["queues"]}

    assert set(QUEUES) == queues
