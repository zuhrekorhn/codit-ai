"""Servislere, RabbitMQ'ya, LiteLLM'e ve Keycloak'a durumlarını HTTP ile sorar (ADR 0023)."""

import asyncio
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import httpx2
from codit_platform.http_client import ServiceClient, ServiceUnavailableError
from codit_platform.status import StatusResponse

from usage_service.domain.system_health import (
    Answers,
    HealthStatus,
    Outbox,
    QueueCounts,
    ServiceReport,
)

logger = logging.getLogger(__name__)

# Panel 5 saniye bekler. Bağlanma ve cevap birlikte bu süreyi aşamaz.
TIMEOUT_SECONDS = 4.0
CONNECT_TIMEOUT_SECONDS = 1.0

_QUEUES_PATH = "/metrics/detailed?vhost=%2F&family=queue_coarse_metrics&family=queue_consumer_count"
_METRIC = re.compile(
    r'^rabbitmq_detailed_queue_(messages|consumers)\{[^}]*queue="([^"]+)"[^}]*\} (\d+)', re.M
)


@dataclass(frozen=True)
class ProbeUrls:
    services: Mapping[str, str]
    rabbitmq: str
    litellm: str
    keycloak: str


class HttpSystemProbes:
    """Hedef başına ayrı istemci açar. Token doğrulayan Keycloak istemcisi paylaşılmaz, yoksa
    buradaki hatalar onun devresini açar ve yönetici girişini etkilerdi."""

    def __init__(
        self,
        urls: ProbeUrls,
        *,
        timeout_seconds: float = TIMEOUT_SECONDS,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout = timeout_seconds

        def client(name: str, url: str) -> ServiceClient:
            return ServiceClient(
                f"{name}-status",
                url,
                connect_timeout=CONNECT_TIMEOUT_SECONDS,
                read_timeout=timeout_seconds,
                # Hata cevabı da bir cevaptır, parça ayaktadır ama sorunludur.
                transient_statuses=frozenset(),
                transport=transport,
            )

        self._services = {name: client(name, url) for name, url in urls.services.items()}
        self._rabbitmq = client("rabbitmq", urls.rabbitmq)
        self._litellm = client("litellm", urls.litellm)
        self._keycloak = client("keycloak", urls.keycloak)

    async def aclose(self) -> None:
        clients = (*self._services.values(), self._rabbitmq, self._litellm, self._keycloak)
        await asyncio.gather(*(client.aclose() for client in clients))

    async def ask_all(self) -> Answers:
        reports, queues, litellm, keycloak = await asyncio.gather(
            asyncio.gather(*(self._ask_service(client) for client in self._services.values())),
            self._ask_queues(),
            self._ask_part(self._litellm, "/health/readiness", _litellm_is_ready),
            self._ask_part(self._keycloak, "/health/ready", _keycloak_is_ready),
        )
        return Answers(
            services=dict(zip(self._services, reports, strict=True)),
            queues=queues,
            litellm=litellm,
            keycloak=keycloak,
        )

    async def _get(self, client: ServiceClient, path: str) -> httpx2.Response | None:
        """Cevap gelmediyse None. Kopan ya da geciken istek tekrar denenmez."""
        try:
            async with asyncio.timeout(self._timeout):
                return await client.get(path, retry=False)
        except (ServiceUnavailableError, TimeoutError):
            return None

    async def _ask_service(self, client: ServiceClient) -> ServiceReport | None:
        response = await self._get(client, "/status")
        if response is None:
            return None
        try:
            response.raise_for_status()
            said = StatusResponse.model_validate(response.json())
        except (httpx2.HTTPStatusError, ValueError):
            _unreadable(client)
            return ServiceReport()
        return ServiceReport(
            database=said.database,
            redis=said.redis or "unknown",
            outbox=None if said.outbox is None else Outbox(**said.outbox.model_dump()),
        )

    async def _ask_queues(self) -> dict[str, QueueCounts] | None:
        response = await self._get(self._rabbitmq, _QUEUES_PATH)
        if response is None or response.status_code != 200:
            return None
        found: dict[str, dict[str, int]] = {}
        for kind, queue, count in _METRIC.findall(response.text):
            found.setdefault(queue, {})[kind] = int(count)
        # İki sayısı da gelmeyen kuyruk yok sayılır, böylece 0 değil bilinmiyor görünür.
        return {queue: QueueCounts(**counts) for queue, counts in found.items() if len(counts) == 2}

    async def _ask_part(
        self, client: ServiceClient, path: str, is_ready: Callable[[object], bool]
    ) -> HealthStatus:
        response = await self._get(client, path)
        if response is None:
            return "unreachable"
        try:
            ready = response.status_code == 200 and is_ready(response.json())
        except ValueError:
            ready = False
        if not ready:
            _unreadable(client)
        return "ok" if ready else "degraded"


def _unreadable(client: ServiceClient) -> None:
    logger.warning("system_health.not_healthy", extra={"service": client.service})


def _litellm_is_ready(body: object) -> bool:
    return isinstance(body, dict) and (body.get("status"), body.get("db")) == (
        "healthy",
        "connected",
    )


def _keycloak_is_ready(body: object) -> bool:
    return isinstance(body, dict) and body.get("status") == "UP"
