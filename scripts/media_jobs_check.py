"""Görselin baştan sona yolunu yerel ortamda dener.

Test kullanıcısı chat'in görsel ucuyla bir sohbet açar. chat media-jobs'ta işi açar ve başlatır,
sahte sağlayıcı görseli üretir, görsel şifrelenip depoya yazılır ve media.completed olayı chat'teki
mesajı kapatır. Sonra kullanıcı görseli dosya ucundan indirir. Başka çalışma alanının yolundan aynı
dosya 404 almalı. Sonra billing'in krediyi düşürdüğüne ve usage'ın işi kayda yazdığına bakılır.

Deneme bitince sohbet silinir. Kalıcı silmeyi beklememek için sohbetin silinme zamanı şimdiye
çekilir ve chat-worker yeniden başlatılır, temizlik görevi açılışta çalışır. conversation.purged
olayıyla media-jobs görseli siler, dosya ucu 404 döner.

Önce bütün profiller açılır (infra/README.md):
    docker compose --profile "*" up -d --build --wait
Sonra repo kökünden:
    uv run python scripts/media_jobs_check.py

Görsel sahte sağlayıcıdan gelir, para harcanmaz. Kredi test kullanıcısının çalışma alanından düşer.
Bir kontrol bile düşerse betik 1 koduyla kapanır. Parolalar .env'den okunur, ekrana yazılmaz.
"""

import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from keycloak_token import USERS, decode_claims, read_env_value, request_token

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
COMPOSE = ["docker", "compose", "--profile", "*"]
GATEWAY = "http://127.0.0.1:8000"
PROMPT = "deniz kenarında bir deniz feneri"
PNG = b"\x89PNG\r\n\x1a\n"
# Olaylar kuyruktan geçip işlenene kadar beklenen en uzun süre, saniye.
SETTLE_WAIT = 15
# Görselin bitmesi için beklenen en uzun süre. Sahte sağlayıcı hemen cevap verir.
IMAGE_WAIT = 60
# chat-worker'ın yeniden açılıp temizliği bitirmesi ve olayın işlenmesi için beklenen süre.
PURGE_WAIT = 90
# Raporların günleri İstanbul saatine göre. Türkiye yaz saati uygulamıyor.
ISTANBUL = timezone(timedelta(hours=3))
# Dosya ucunun her cevapta göndermesi gereken başlıklar (services/media-jobs/README.md).
FILE_HEADERS = {
    "content-type": "image/png",
    "x-content-type-options": "nosniff",
    "content-security-policy": "sandbox; default-src 'none'",
}
# Kalıcı silmeyi şimdiye çeker. Kimlik argüman olarak gelir, uuid olarak denetlenmiştir.
PURGE_NOW = (
    "UPDATE tbl_conversations SET purge_after = now() WHERE id = '{}' AND deleted_at IS NOT NULL"
)


def request_problems(status: int, body: Mapping[str, Any]) -> list[str]:
    """Görsel isteğinin kabul edilip edilmediğini söyler. Liste boşsa mesaj bekliyor."""
    if status != 201:
        found = [f"görsel ucu {status} döndü ({body.get('code')})"]
        if status == 402:
            # Hoş geldin kredisinin görselde kullanılıp kullanılmayacağı henüz karara bağlanmadı.
            found.append(
                "kredi yetmedi. Panelin Kullanıcılar sayfasından test kullanıcısının çalışma "
                "alanına kredi verip tekrar dene"
            )
        return found
    if (body["kind"], body["status"]) != ("image", "pending"):
        return [f"mesaj {body['kind']} ve {body['status']}, bekleyen görsel bekleniyordu"]
    return []


def message_problems(message: Mapping[str, Any]) -> list[str]:
    """Görsel mesajının tamamlanıp tek dosyasını alıp almadığını söyler."""
    if message["status"] != "completed":
        return [f"mesaj {message['status']} kaldı ({message.get('error_code')})"]
    if len(message["files"]) != 1:
        return [f"tamamlanan mesajda {len(message['files'])} dosya var, 1 bekleniyordu"]
    return []


def download_problems(status: int, headers: Mapping[str, str], body: bytes) -> list[str]:
    """Kullanıcının indirdiği dosyada eksik olanı söyler."""
    if status != 200:
        return [f"dosya ucu {status} döndü"]
    found = [
        f"{name} başlığı {headers.get(name)!r}, {value!r} bekleniyordu"
        for name, value in FILE_HEADERS.items()
        if headers.get(name) != value
    ]
    if not body.startswith(PNG):
        found.append("indirilen dosya PNG değil")
    return found


def credit_problems(before: Mapping[str, int], after: Mapping[str, int]) -> list[str]:
    """İş bitince kredi düşmüş ve işin rezervi kapanmış olmalı."""
    found = []
    if after["available_millicredits"] >= before["available_millicredits"]:
        found.append("kullanılabilir kredi düşmedi")
    if after["reserved_millicredits"] > before["reserved_millicredits"]:
        found.append("işin rezervi kapanmadı")
    return found


def usage_problems(items: Sequence[Mapping[str, Any]], since: str) -> list[str]:
    """İşin tamamlanan medya kaydı, bir tutarla ve deneme başladıktan sonra yazılmış olmalı."""
    start = datetime.fromisoformat(since)
    for item in items:
        if (
            (item["source"], item["status"]) == ("media", "completed")
            and item["cost"] > 0
            and datetime.fromisoformat(item["occurred_at"]) >= start
        ):
            return []
    return ["usage'da işin kaydı bulunamadı"]


def _wait(problems: Callable[[], list[str]], seconds: float = SETTLE_WAIT) -> list[str]:
    """Olaylar ayrı süreçlerde işlenir. Sorun kalmayana ya da süre dolana kadar tekrar bakar."""
    deadline = time.monotonic() + seconds
    while (found := problems()) and time.monotonic() < deadline:
        time.sleep(0.5)
    return found


def _request(
    token: str, method: str, path: str, body: Any = None, headers: Mapping[str, str] | None = None
) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode()
    all_headers = {"Authorization": f"Bearer {token}", **(headers or {})}
    if data is not None:
        all_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(  # noqa: S310 (yerel adres)
        GATEWAY + path, data=data, method=method, headers=all_headers
    )
    try:
        with urllib.request.urlopen(request, timeout=40) as response:  # noqa: S310 (yerel adres)
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        raw = error.read()
        return error.code, json.loads(raw) if raw else {}


def _get_json(token: str, path: str) -> Any:
    return _request(token, "GET", path)[1]


def _download(token: str, workspace_id: str, file_id: str) -> tuple[int, dict[str, str], bytes]:
    url = f"{GATEWAY}/v1/workspaces/{workspace_id}/files/{file_id}/content"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 (yerel adres)
            headers = {name.lower(): value for name, value in response.headers.items()}
            return response.status, headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, {}, b""


def _finished(token: str, workspace_id: str, message_id: str) -> dict[str, Any]:
    """Arayüz gibi mesajı okuyarak görselin bitmesini bekler."""
    path = f"/v1/workspaces/{workspace_id}/messages/{message_id}"
    deadline = time.monotonic() + IMAGE_WAIT
    message: dict[str, Any] = _get_json(token, path)
    while message["status"] == "pending" and time.monotonic() < deadline:
        time.sleep(1)
        message = _get_json(token, path)
    return message


def _purge(token: str, workspace_id: str, conversation_id: str) -> list[str]:
    """Sohbeti siler ve kalıcı silmeyi beklemeden çalıştırır."""
    path = f"/v1/workspaces/{workspace_id}/conversations/{conversation_id}"
    status, _ = _request(token, "DELETE", path)
    if status != 204:
        return [f"sohbet silme {status} döndü"]
    sql = PURGE_NOW.format(uuid.UUID(conversation_id))
    psql = [*COMPOSE, "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "chat", "-c", sql]
    restart = [*COMPOSE, "restart", "chat-worker"]
    for command in (psql, restart):
        result = subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
            command, cwd=ROOT, capture_output=True, encoding="utf-8", check=False
        )
        if result.returncode != 0:
            return [result.stderr.strip() or f"{command[3]} çalışmadı"]
    return []


def _line(ok: bool, text: str, problems: list[str]) -> bool:
    sys.stdout.write(f"{'TAMAM' if ok else 'HATA '}  {text}\n")
    for problem in problems:
        sys.stdout.write(f"       {problem}\n")
    return ok


def _check_file(token: str, workspace_id: str, file_id: str) -> bool:
    status, headers, body = _download(token, workspace_id, file_id)
    found = download_problems(status, headers, body)
    ok = _line(not found, f"kullanıcı görseli indirdi ({len(body)} bayt)", found)
    # Kullanıcı başka bir çalışma alanının yolundan aynı dosyayı isterse dosya yok sayılır.
    other, _, _ = _download(token, str(uuid.uuid4()), file_id)
    wrong = [] if other == 404 else [f"başka çalışma alanının yolu {other} döndü, 404 bekleniyordu"]
    return _line(not wrong, "başka çalışma alanının yolundan dosya görünmüyor", wrong) and ok


def _check_records(token: str, credits: str, before: dict[str, int], since: str) -> bool:
    found = _wait(lambda: credit_problems(before, _get_json(token, credits)))
    ok = _line(not found, "billing krediyi düşürdü ve rezervi kapattı", found)
    password = read_env_value(ENV_FILE, "KEYCLOAK_TEST_USER_PASSWORD")
    admin = request_token(USERS["admin"], password)
    today = datetime.now(ISTANBUL).date().isoformat()
    requests = f"/v1/admin/usage/requests?from={today}&to={today}&status=completed"
    found = _wait(lambda: usage_problems(_get_json(admin, requests)["items"], since))
    return _line(not found, "usage işi tutarıyla kayda yazdı", found) and ok


def _check_purge(token: str, workspace_id: str, conversation_id: str, file_id: str) -> bool:
    found = _purge(token, workspace_id, conversation_id)
    if not found:

        def still_there() -> list[str]:
            status, _, _ = _download(token, workspace_id, file_id)
            return [] if status == 404 else [f"dosya ucu {status} döndü, 404 bekleniyordu"]

        found = _wait(still_there, PURGE_WAIT)
    return _line(not found, "sohbet silindi, görsel de silindi", found)


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    password = read_env_value(ENV_FILE, "KEYCLOAK_TEST_USER_PASSWORD")
    token = request_token(USERS["kullanici"], password)
    workspace_id = decode_claims(token)["wids"][0]

    credits = f"/v1/workspaces/{workspace_id}/credits"
    before = _get_json(token, credits)
    since = datetime.now(UTC).isoformat()
    body = {
        "content": [{"type": "text", "text": PROMPT}],
        "image": {"aspect": "square", "quality": "low"},
    }
    status, sent = _request(
        token,
        "POST",
        f"/v1/workspaces/{workspace_id}/conversations/images",
        body,
        {"Idempotency-Key": str(uuid.uuid4())},
    )
    found = request_problems(status, sent)
    if not _line(not found, "chat görsel isteğini aldı, mesaj bekliyor", found):
        sys.exit(1)
    message = _finished(token, workspace_id, sent["id"])
    found = message_problems(message)
    if not _line(not found, "görsel üretildi ve mesaj olayla kapandı", found):
        sys.exit(1)
    file_id = message["files"][0]["file_id"]
    ok = _check_file(token, workspace_id, file_id)
    ok = _check_records(token, credits, before, since) and ok
    ok = _check_purge(token, workspace_id, message["conversation_id"], file_id) and ok
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
