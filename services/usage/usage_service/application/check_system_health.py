"""Kullanım senaryosu: sistemin şu anki durumu."""

from datetime import UTC, datetime

from usage_service.domain.system_health import SystemHealth, judge
from usage_service.ports.system_probes import SystemProbes


class CheckSystemHealth:
    def __init__(self, probes: SystemProbes) -> None:
        self._probes = probes

    async def __call__(self) -> SystemHealth:
        return judge(await self._probes.ask_all(), datetime.now(UTC))
