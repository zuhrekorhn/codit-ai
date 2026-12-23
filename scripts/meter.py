"""Ölçüm betiklerinin harcama sayacı (#848).

Betikler LiteLLM'e doğrudan sorar. Uygulamanın harcama sınırları onları görmez, istekleri de
kendiliğinden kayda girmez. Ücretli istek gönderen her betik bu sayacı kullanır:

    with Meter("Uzun sohbet, 144.000 token") as meter:
        if meter.reserve(worst):
            ...
            meter.settle(worst, row)

Sayaç her isteği eval-results/measurements/ klasörüne yazar. Aynı adlı ölçüm yeniden çalışırsa
eski harcaması da sınıra sayılır. Betik bitince ya da yarıda kalınca istekler model servisine
verilir ve panelde ölçümün adıyla görünür. Servis kapalıysa sonraki çalıştırmada gönderilir.
"""

import json
import re
import subprocess
import sys
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

from model_service.domain.model_try import try_error

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "eval-results" / "measurements"

MICROCENTS_PER_DOLLAR = 100_000_000
# Bir ölçümün en fazla tutarı, dolar. Artırmadan önce tutar önbelleksiz hesaplanmalı: sorular aynı
# anda gidince önbellek tutmuyor. Bir ölçüm bu yüzden tahminin beş katına çıkmıştı.
LIMIT_DOLLARS = 3

Row = dict[str, Any]


def dollars(cost: int) -> str:
    """USD mikro-cent tutarı dolar olarak yazar."""
    ten_thousandths = cost * 10_000 // MICROCENTS_PER_DOLLAR
    return f"{ten_thousandths // 10_000},{ten_thousandths % 10_000:04d} $"


def request_row(
    model: str,
    effort: str | None,
    result: dict[str, Any],
    *,
    asked_at: datetime | None = None,
) -> Row:
    """Bir isteğin kayda giden hali. Soru ve cevap metni yazılmaz.

    result: eval_run.send_request'in sonucu ya da {"error", "charged", "cost"}.
    """
    row: Row = {
        "id": str(uuid.uuid4()),
        "model": model,
        "asked_at": (asked_at or datetime.now(UTC)).isoformat(),
        # Kayıt servisi yalnızca katalogdaki ayarları tanır.
        "reasoning_effort": effort if effort in ("none", "low", "medium") else None,
        "cost": result["cost"],
    }
    if "error" in result:
        return row | {"error": try_error(result["error"]), "may_be_billed": result["charged"]}
    names = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_tokens")
    usage = {name: result.get(name, 0) for name in names}
    return row | {
        "finish_reason": result.get("finish_reason"),
        "latency_ms": result.get("total_ms"),
        "usage": usage | {"reasoning_tokens": result.get("reasoning_tokens")},
    }


def send_to_model(rows: Sequence[Row]) -> None:
    """İstekleri model kapsayıcısındaki komuta verir (services/model/README.md)."""
    command = ["docker", "compose", "exec", "-T", "model"]
    command += ["python", "-m", "model_service.record_script_requests"]
    lines = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    result = subprocess.run(  # noqa: S603 (komut bu dosyadan gelir)
        command, cwd=ROOT, input=lines, capture_output=True, encoding="utf-8", check=False
    )
    if result.returncode != 0:
        raise OSError(result.stderr.strip()[-500:] or "model kapsayıcısı cevap vermedi")


class Meter:
    def __init__(
        self,
        name: str,
        limit: int = LIMIT_DOLLARS * MICROCENTS_PER_DOLLAR,
        *,
        folder: Path = FOLDER,
        send: Callable[[Sequence[Row]], None] = send_to_model,
    ) -> None:
        self.name = name
        self._limit = limit
        self._send = send
        self._path = folder / f"{re.sub(r'[^\w.-]+', '_', name)}.jsonl"
        self._sent_path = self._path.with_suffix(".sent")
        self.used = sum(row["cost"] for row in self._rows())

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.report()

    def reserve(self, worst: int) -> bool:
        """İstek en pahalı haliyle bile sınıra sığıyorsa yer ayırır. Yoldaki istekler de sayılır."""
        if self.used + worst > self._limit:
            return False
        self.used += worst
        return True

    def settle(self, worst: int, row: Row) -> None:
        """Ayrılan yerin yerine gerçek tutarı koyar ve isteği dosyaya yazar."""
        self.used += row["cost"] - worst
        self.add(row)

    def add(self, row: Row) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(row | {"run_name": self.name}, ensure_ascii=False) + "\n")

    def report(self) -> None:
        """Gönderilmemiş istekleri kayda verir. Hata ölçümün sonucunu bozmaz, yalnızca yazılır."""
        rows = self._rows()
        sent = int(self._sent_path.read_text()) if self._sent_path.exists() else 0
        # Sahte modele para ödenmez, kaydı da gerekmez.
        waiting = [_recorded(row) for row in rows[sent:] if not row["model"].startswith("fake-")]
        if waiting:
            try:
                self._send(waiting)
            except OSError as error:
                sys.stdout.write(f"Harcama panele yazılamadı, sonra yeniden denenecek: {error}\n")
                return
        if rows:
            self._sent_path.write_text(str(len(rows)))
        sys.stdout.write(f"{self.name}: {dollars(self.used)} harcandı.\n")

    def _rows(self) -> list[Row]:
        if not self._path.exists():
            return []
        # splitlines kullanılmaz, metindeki U+2028 gibi karakterlerde de satır böler.
        return [json.loads(line) for line in self._path.read_text("utf-8").split("\n") if line]


def _recorded(row: Row) -> Row:
    # Tutarı servis kendi fiyatıyla hesaplar.
    return {key: value for key, value in row.items() if key != "cost"}
