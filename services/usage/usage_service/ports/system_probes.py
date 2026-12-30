"""Sistemin parçalarına durumlarını sorma. Gerçek hali adapters/system_probes.py'de."""

from typing import Protocol

from usage_service.domain.system_health import Answers


class SystemProbes(Protocol):
    async def ask_all(self) -> Answers:
        """Hepsine aynı anda sorar. Cevap vermeyen parça hata fırlatmaz, cevapta öyle görünür."""
        ...
