"""LiteLLM'in görsel isteğini tekrar etmediğini ve isteğin metnini log'a yazmadığını dener.

Görsel isteği ücretlidir. LiteLLM hatada isteği yeniden gönderirse bir görselin parası iki kez
ödenir. media-jobs bunun olmadığına güvenir (docs/adr/0010-litellm-gecidi.md). LiteLLM bu
davranışı bir sürümde değiştirirse hiçbir hata görünmez, yalnızca fatura büyür.

LiteLLM'in sürümünü değiştirince önce yeni kapsayıcıyı açıp bu betiği çalıştırırım. Sonuç TAMAM
ise aşağıdaki VERIFIED_VERSION'ı yeni sürüme çeviririm. Çevirmezsem testler kırmızı kalır.

    docker compose --profile llm up -d --wait litellm fake-provider
    uv run python scripts/litellm_image_check.py

LiteLLM ve fake-provider Docker dışında çalışıyorsa log dosyaları verilir. Anahtar
LITELLM_MASTER_KEY ortam değişkeninde varsa .env yerine o kullanılır:

    uv run python scripts/litellm_image_check.py --litellm-log litellm.log --fake-log fake.log

İstekler sahte sağlayıcıya gider, para harcanmaz. Her görsel modeline bir istek gönderilir.
Sahte sağlayıcı gelen her görsel isteğini log'una yazar, betik bunları sayar.
"""

import argparse
import io
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from keycloak_token import ENV_FILE, read_env_value

ROOT = Path(__file__).resolve().parents[1]
VERIFIED_VERSION = "1.114.2"
GATEWAY = "http://127.0.0.1:4000"
# Takılan istekte istemci bu kadar bekleyip bağlantıyı kapatır.
CLIENT_GIVES_UP_SECONDS = 3.0
# LiteLLM isteği tekrar edecek olsaydı bu sürede ederdi.
SETTLE_SECONDS = 3.0


@dataclass(frozen=True)
class Expected:
    # None: istemci beklemeyi bırakır, cevap gelmez.
    status: int | None
    error_type: str | None = None


# LiteLLM'deki model adı ve beklenen cevap (infra/litellm/config.yaml, infra/fake-provider).
EXPECTED: dict[str, Expected] = {
    "fake-image": Expected(200),
    "fake-image-no-usage": Expected(200),
    "fake-image-reject": Expected(400, "image_generation_user_error"),
    "fake-image-error": Expected(500, "internal_server_error"),
    "fake-image-busy": Expected(429, "throttling_error"),
    # Sağlayıcının bağlantısı koptuğunda da 500 ve aynı tür gelir. İkisi ayırt edilemez.
    "fake-image-cut": Expected(500, "internal_server_error"),
    "fake-image-hang": Expected(None),
}


@dataclass(frozen=True)
class Answer:
    status: int | None
    error_type: str | None


def upstream(model: str) -> str:
    """LiteLLM'in sahte sağlayıcıya gönderdiği ad: fake-image-cut → gpt-image-fake-cut."""
    return "gpt-image-fake" + model.removeprefix("fake-image")


def received(fake_log: str) -> Counter[str]:
    """Sahte sağlayıcıya gelen görsel isteklerinin modele göre sayısı."""
    return Counter(
        line.removesuffix(" received")
        for line in fake_log.splitlines()
        if line.endswith(" received")
    )


def problems(
    answers: Mapping[str, Answer], counts: Counter[str], litellm_log: str, secret: str
) -> list[str]:
    """Beklenenden farklı çıkanlar. Liste boşsa deneme geçmiştir."""
    found = []
    for model, expected in EXPECTED.items():
        answer = answers[model]
        if answer.status != expected.status:
            found.append(f"{model}: durum {answer.status}, {expected.status} bekleniyordu")
        elif expected.error_type is not None and answer.error_type != expected.error_type:
            found.append(f"{model}: tür {answer.error_type}, {expected.error_type} bekleniyordu")
        if counts[upstream(model)] != 1:
            found.append(f"{model}: sağlayıcıya {counts[upstream(model)]} istek gitti, 1 olmalı")
    if secret in litellm_log:
        found.append("isteğin metni LiteLLM'in log'unda geçiyor")
    return found


class Logs:
    """Bir sürecin log'u. Yalnızca mark()'tan sonra yazılanlar okunur."""

    def __init__(self, service: str, path: Path | None) -> None:
        self._service = service
        self._path = path
        self._since = datetime.now(UTC)
        self._offset = 0

    def mark(self) -> None:
        self._since = datetime.now(UTC)
        if self._path is not None:
            self._offset = self._path.stat().st_size

    def read(self) -> str:
        if self._path is not None:
            with self._path.open("rb") as file:
                file.seek(self._offset)
                return file.read().decode("utf-8", errors="replace")
        command = ["docker", "compose", "--profile", "*", "logs", "--no-log-prefix"]
        command += ["--since", self._since.isoformat(), self._service]
        result = subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
            command,
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
        return result.stdout + result.stderr


def _post(path: str, key: str, body: dict[str, object], timeout: float) -> Answer:
    request = urllib.request.Request(  # noqa: S310 (adres sabit, yerel)
        GATEWAY + path,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return Answer(response.status, None)
    except urllib.error.HTTPError as error:
        error_type = json.loads(error.read() or b"{}").get("error", {}).get("type")
        return Answer(error.code, error_type)
    except TimeoutError:
        return Answer(None, None)
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            return Answer(None, None)
        raise


def ask(key: str, secret: str) -> dict[str, Answer]:
    """Her görsel modeline bir istek, sonra metin modelinde bir hata (o da log'a bakılır)."""
    answers = {
        model: _post(
            "/v1/images/generations",
            key,
            {
                "model": model,
                "prompt": f"{secret} deniz feneri",
                "size": "1024x1024",
                "quality": "low",
                "n": 1,
                "output_format": "png",
            },
            CLIENT_GIVES_UP_SECONDS if expected.status is None else 60,
        )
        for model, expected in EXPECTED.items()
    }
    _post(
        "/v1/chat/completions",
        key,
        {"model": "fake-error", "messages": [{"role": "user", "content": f"{secret} şeker"}]},
        60,
    )
    return answers


def main() -> None:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--litellm-log", type=Path, help="LiteLLM Docker dışındaysa log dosyası")
    parser.add_argument("--fake-log", type=Path, help="fake-provider Docker dışındaysa log dosyası")
    arguments = parser.parse_args()
    litellm_logs = Logs("litellm", arguments.litellm_log)
    fake_logs = Logs("fake-provider", arguments.fake_log)
    litellm_logs.mark()
    fake_logs.mark()
    # Türkçe harfli, her çalıştırmada başka bir işaret. Eski log satırları sonucu karıştırmaz.
    secret = f"gizli-ışık-{uuid.uuid4().hex[:8]}"
    key = os.environ.get("LITELLM_MASTER_KEY") or read_env_value(ENV_FILE, "LITELLM_MASTER_KEY")
    answers = ask(key, secret)
    time.sleep(SETTLE_SECONDS)
    found = problems(answers, received(fake_logs.read()), litellm_logs.read(), secret)
    for model, answer in answers.items():
        sys.stdout.write(f"       {model}: {answer.status} {answer.error_type or ''}\n")
    for problem in found:
        sys.stdout.write(f"HATA   {problem}\n")
    if found:
        raise SystemExit(1)
    sys.stdout.write("TAMAM  LiteLLM görsel isteğini tekrar etmiyor, metni log'a yazmıyor\n")


if __name__ == "__main__":
    main()
