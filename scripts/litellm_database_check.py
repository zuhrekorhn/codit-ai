"""LiteLLM'in veritabanına mesaj metni ve açık sağlayıcı anahtarı yazmadığını dener.

LiteLLM'in veritabanında yalnızca sağlayıcı anahtarları durmalı, onlar da şifreli
(docs/adr/0010-litellm-gecidi.md). Bu kaydı kapatan ayarlar bir sürümde değişirse hiçbir hata
görünmez, mesajlar sessizce ikinci bir yerde birikir. Bu yüzden LiteLLM'in sürümünü değiştirince
bu betiği de çalıştırırım:

    docker compose --profile llm up -d --wait litellm fake-provider
    uv run python scripts/litellm_database_check.py

Betik sahte modellere işaretli mesajlar ve görseller gönderir, işaretli bir anahtar kaydeder. Sonra
veritabanının tamamını ve log'u okuyup bu işaretleri arar. Kaydettiği anahtarı siler. Para
harcanmaz. İçeriği ekrana yazmaz, yalnızca tablo adlarını ve satır sayılarını yazar.
"""

import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from itertools import product
from pathlib import Path

from keycloak_token import ENV_FILE, read_env_value

ROOT = Path(__file__).resolve().parents[1]
VERIFIED_VERSION = "1.114.2"
GATEWAY = "http://127.0.0.1:4000"
# LiteLLM kayıtlarını biriktirip toplu yazar. Yazacak olsaydı bu sürede yazardı.
SETTLE_SECONDS = 45.0
# Model adı ve cevabın akarak istenip istenmediği. Başarı, hata ve yarıda kopan cevap ayrı
# yollardan kaydedilir, bu yüzden üçü de var.
CHATS = (
    ("fake-chat", False),
    ("fake-chat", True),
    ("fake-error", False),
    ("fake-error", True),
    ("fake-cut", True),
)
IMAGES = ("fake-image", "fake-image-reject", "fake-image-error")
# İçinde satır olması beklenen tek iş tablosu.
CREDENTIALS_TABLE = "LiteLLM_CredentialsTable"
# İstek ya da harcama başına satır yazılan tablolar. Hiçbirinde satır olmamalı.
REQUEST_TABLES = ("LiteLLM_SpendLogs", "LiteLLM_ErrorLogs", "LiteLLM_Daily")
# Bunlar kapatılamıyor. Gün, uç ve hata kodu başına yalnızca toplam istek sayısını tutuyor. İçinde
# kullanıcı, model ya da metin yok.
COUNTER_TABLES = ("LiteLLM_DailyGatewayRequests", "LiteLLM_DailyGatewayFailedRequests")


def call(method: str, path: str, key: str, body: dict[str, object] | None = None) -> int:
    request = urllib.request.Request(  # noqa: S310 - adres sabit ve yerel
        GATEWAY + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            response.read()
            return int(response.status)
    except urllib.error.HTTPError as error:
        return error.code


def ask(key: str, marker: str) -> None:
    # Eklenen görsel base64 olarak gider. İşaret de geçerli bir base64'tür, bu yüzden aynen aranır.
    image = {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{marker}"}}
    contents: tuple[object, ...] = (f"{marker} merhaba", [image])
    for (model, stream), content in product(CHATS, contents):
        messages = [{"role": "user", "content": content}]
        call(
            "POST",
            "/v1/chat/completions",
            key,
            {"model": model, "stream": stream, "max_tokens": 50, "messages": messages},
        )
    for model in IMAGES:
        call(
            "POST",
            "/v1/images/generations",
            key,
            {"model": model, "prompt": f"{marker} deniz feneri", "size": "1024x1024", "n": 1},
        )


def compose(*arguments: str) -> str:
    # LiteLLM log'u stderr'e de yazar. İkisi birlikte okunur.
    result = subprocess.run(  # noqa: S603
        ["docker", "compose", "--profile", "llm", *arguments],  # noqa: S607
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    return result.stdout.decode("utf-8", errors="replace")


def dump() -> str:
    return compose("exec", "-T", "postgres", "pg_dump", "-U", "postgres", "--data-only", "litellm")


def row_counts(text: str) -> dict[str, int]:
    """pg_dump çıktısındaki dolu tablolar ve satır sayıları."""
    counts: dict[str, int] = {}
    table = None
    for line in text.splitlines():
        if line.startswith("COPY "):
            table = line.split()[1].removeprefix("public.").strip('"')
            counts[table] = 0
        elif line == "\\.":
            table = None
        elif table is not None:
            counts[table] += 1
    return {name: count for name, count in counts.items() if count}


def problems(text: str, log: str, message: str, secret: str) -> list[str]:
    counts = row_counts(text)
    found = []
    if CREDENTIALS_TABLE not in counts:
        found.append("Denenen anahtar veritabanında yok, sonuç bir şey göstermiyor")
    for place, content in (("veritabanında", text), ("log'da", log)):
        if message in content:
            found.append(f"Mesajın metni {place} duruyor")
        if secret in content:
            found.append(f"Sağlayıcı anahtarı {place} açık duruyor")
    found.extend(
        f"{name} tablosuna {count} satır yazılmış"
        for name, count in counts.items()
        if name.startswith(REQUEST_TABLES) and name not in COUNTER_TABLES
    )
    return found


def main() -> None:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    key = read_env_value(ENV_FILE, "LITELLM_MASTER_KEY")
    # Yalnızca harf ve rakam: Türkçe harf JSON'da başka yazılır ve arama onu kaçırır.
    message, secret = uuid.uuid4().hex, f"sk-{uuid.uuid4().hex}"
    name = f"kontrol-{uuid.uuid4().hex[:8]}"
    since = datetime.now(UTC).isoformat()
    created = call(
        "POST",
        "/credentials",
        key,
        {"credential_name": name, "credential_values": {"api_key": secret}, "credential_info": {}},
    )
    try:
        ask(key, message)
        time.sleep(SETTLE_SECONDS)
        text = dump()
    finally:
        deleted = call("DELETE", f"/credentials/{name}", key)
    log = compose("logs", "--no-color", "--since", since, "litellm")
    found = problems(text, log, message, secret)
    if name in dump():
        found.append("Silinen anahtar veritabanında duruyor")
    sys.stdout.write(f"       anahtar kaydı {created}, silme {deleted}\n")
    for table, count in row_counts(text).items():
        sys.stdout.write(f"       {table}: {count} satır\n")
    for problem in found:
        sys.stdout.write(f"HATA   {problem}\n")
    if found:
        raise SystemExit(1)
    sys.stdout.write("TAMAM  Mesaj yazılmıyor, anahtar şifreli duruyor\n")


if __name__ == "__main__":
    main()
