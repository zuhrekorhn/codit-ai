"""Ölçümler (metric): Grafana'da görünen sayıların son değerleri.

Değerler arka planda, configure_telemetry'nin kurduğu göndericiyle gider. Etiketlere kullanıcı ya
da çalışma alanı kimliği konmaz (libs/platform/README.md, İzleme verisi kuralı).
"""

import time
from collections.abc import Iterable, Mapping

from opentelemetry import metrics
from opentelemetry.metrics import CallbackOptions, Meter, Observation

_meter = metrics.get_meter(__name__)


class LatestGauge:
    """Son okunan değeri gönderen ölçüm.

    max_age verilirse ondan eski değer gönderilmez. Okuma durunca panoda eski sayı donup kalmaz,
    "veri yok" görünür.
    """

    def __init__(
        self,
        name: str,
        *,
        unit: str,
        description: str,
        max_age: float | None = None,
        meter: Meter = _meter,
    ) -> None:
        self._max_age = max_age
        self._values: dict[tuple[tuple[str, str], ...], tuple[float, float]] = {}
        meter.create_observable_gauge(
            name, callbacks=[self._observe], unit=unit, description=description
        )

    def set(self, value: float, labels: Mapping[str, str] | None = None) -> None:
        self._values[tuple(sorted((labels or {}).items()))] = (value, time.monotonic())

    def _observe(self, _: CallbackOptions) -> Iterable[Observation]:
        # Gönderici ayrı bir iş parçacığında çalışır, sözlük o sırada değişebilir.
        now = time.monotonic()
        for labels, (value, read_at) in list(self._values.items()):
            if self._max_age is None or now - read_at <= self._max_age:
                yield Observation(value, dict(labels))


_last_success = LatestGauge(
    "codit.task.last_success",
    unit="s",
    description="Arka plan işinin en son başarıyla bittiği an (Unix saati).",
)


def task_succeeded(task: str) -> None:
    """İşin bir turu hatasız bitti. İş takılırsa ya da hep hata verirse bu an ilerlemez."""
    _last_success.set(time.time(), {"task": task})
