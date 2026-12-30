"""Sistemin anlık durumu: cevaplardan her parçanın durumunu çıkaran kurallar (ADR 0023)."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

HealthStatus = Literal["ok", "degraded", "unreachable", "unknown"]
ServiceName = Literal["account", "chat", "model", "billing", "usage", "media-jobs"]
WorkerName = Literal[
    "account-worker",
    "chat-worker",
    "model-worker",
    "billing-worker",
    "usage-worker",
    "media-jobs-worker",
]
DependencyName = Literal["postgresql", "redis", "rabbitmq", "litellm", "keycloak"]
# Olay dinleyen servisler.
ConsumerName = Literal["chat", "billing", "usage", "media-jobs"]

# Olay panosundaki "En eski bekleyen olay" kartıyla aynı sınır.
OUTBOX_DELAY_LIMIT_SECONDS = 300


@dataclass(frozen=True)
class ServiceSpec:
    """Servisin neyi olduğu. Servis cevap vermediğinde de bilinmesi gerektiği için burada durur."""

    name: ServiceName
    worker: WorkerName
    # Worker'ın dinlediği kuyruk. Dinleyeni yoksa worker kapalıdır.
    worker_queue: str
    uses_redis: bool = False
    publishes_events: bool = True


SERVICES = (
    ServiceSpec("account", "account-worker", "account-worker.alive"),
    ServiceSpec("chat", "chat-worker", "chat.events", uses_redis=True),
    ServiceSpec("model", "model-worker", "model-worker.alive", uses_redis=True),
    ServiceSpec("billing", "billing-worker", "billing.events", publishes_events=False),
    ServiceSpec("usage", "usage-worker", "usage.events", publishes_events=False),
    ServiceSpec("media-jobs", "media-jobs-worker", "media-jobs.events"),
)
CONSUMERS: tuple[ConsumerName, ...] = ("chat", "billing", "usage", "media-jobs")


@dataclass(frozen=True)
class Outbox:
    waiting: int
    held: int
    oldest_delay_seconds: int


@dataclass(frozen=True)
class ServiceReport:
    """Cevap veren servisin kendisi için söyledikleri. Söyleyemediği parça unknown kalır."""

    database: HealthStatus = "unknown"
    redis: HealthStatus = "unknown"
    outbox: Outbox | None = None


@dataclass(frozen=True)
class QueueCounts:
    messages: int
    consumers: int


@dataclass(frozen=True)
class Answers:
    """Sorulanların cevapları. Cevap vermeyen servis None olur, kuyruklar okunamadıysa None."""

    services: Mapping[str, ServiceReport | None]
    queues: Mapping[str, QueueCounts] | None
    litellm: HealthStatus
    keycloak: HealthStatus


@dataclass(frozen=True)
class ServiceHealth:
    name: ServiceName
    status: HealthStatus
    database: HealthStatus
    redis: HealthStatus | None
    publishes_events: bool
    outbox: Outbox | None


@dataclass(frozen=True)
class WorkerHealth:
    name: WorkerName
    status: HealthStatus


@dataclass(frozen=True)
class DependencyHealth:
    name: DependencyName
    status: HealthStatus


@dataclass(frozen=True)
class QueueHealth:
    service: ConsumerName
    status: HealthStatus
    waiting: int | None
    dead_lettered: int | None


@dataclass(frozen=True)
class SystemHealth:
    checked_at: datetime
    services: tuple[ServiceHealth, ...]
    workers: tuple[WorkerHealth, ...]
    dependencies: tuple[DependencyHealth, ...]
    queues: tuple[QueueHealth, ...]


def judge(answers: Answers, checked_at: datetime) -> SystemHealth:
    services = tuple(_service(spec, answers.services.get(spec.name)) for spec in SERVICES)
    queues = answers.queues
    return SystemHealth(
        checked_at=checked_at,
        services=services,
        workers=tuple(
            WorkerHealth(spec.worker, _worker((queues or {}).get(spec.worker_queue)))
            for spec in SERVICES
        ),
        dependencies=(
            DependencyHealth("postgresql", _shared(service.database for service in services)),
            DependencyHealth("redis", _shared(s.redis for s in services if s.redis is not None)),
            DependencyHealth("rabbitmq", "unreachable" if queues is None else "ok"),
            DependencyHealth("litellm", answers.litellm),
            DependencyHealth("keycloak", answers.keycloak),
        ),
        queues=tuple(_queue(name, queues or {}) for name in CONSUMERS),
    )


def _service(spec: ServiceSpec, report: ServiceReport | None) -> ServiceHealth:
    said = report or ServiceReport()
    return ServiceHealth(
        name=spec.name,
        status="unreachable" if report is None else _own_status(spec, report),
        database=said.database,
        redis=said.redis if spec.uses_redis else None,
        publishes_events=spec.publishes_events,
        outbox=said.outbox if spec.publishes_events else None,
    )


def _own_status(spec: ServiceSpec, report: ServiceReport) -> HealthStatus:
    healthy = report.database == "ok"
    if spec.uses_redis:
        healthy = healthy and report.redis == "ok"
    if spec.publishes_events:
        healthy = (
            healthy
            and report.outbox is not None
            and report.outbox.oldest_delay_seconds < OUTBOX_DELAY_LIMIT_SECONDS
        )
    return "ok" if healthy else "degraded"


def _worker(queue: QueueCounts | None) -> HealthStatus:
    if queue is None:
        return "unknown"
    return "ok" if queue.consumers > 0 else "unreachable"


def _shared(seen: Iterable[HealthStatus]) -> HealthStatus:
    """Servislerin ortak kullandığı bir parçanın durumu, onların gördüğünden çıkarılır."""
    known = {status for status in seen if status != "unknown"}
    if not known:
        return "unknown"
    return known.pop() if len(known) == 1 else "degraded"


def _queue(service: ConsumerName, queues: Mapping[str, QueueCounts]) -> QueueHealth:
    waiting = queues.get(f"{service}.events")
    dead = queues.get(f"{service}.events.dlq")
    status: HealthStatus = "ok"
    if dead is not None and dead.messages > 0:
        status = "degraded"
    elif waiting is None or dead is None:
        status = "unknown"
    return QueueHealth(
        service=service,
        status=status,
        waiting=None if waiting is None else waiting.messages,
        dead_lettered=None if dead is None else dead.messages,
    )
