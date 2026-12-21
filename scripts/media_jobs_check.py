"""Görselin baştan sona yolunu yerel ortamda dener.

İş açılır, başlatılır, sahte sağlayıcı görseli üretir, görsel şifrelenip depoya yazılır, sonra test
kullanıcısı onu dosya ucundan indirir. Başka çalışma alanının yolundan aynı dosya 404 almalı.

Önce bütün profiller açılır (infra/README.md):
    docker compose --profile "*" up -d --build --wait
Sonra repo kökünden:
    uv run python scripts/media_jobs_check.py

İş chat'in yerine açılır: istekler chat konteynerinin içinden, chat'in servis token'ıyla gider.
chat'te bu işlerin mesajı yoktur. Görsel sahte sağlayıcıdan gelir, para harcanmaz. Kredi test
kullanıcısının çalışma alanından ayrılır. #355'e kadar düşmez, olaylar da ölü mektup kuyruğuna
gider (services/media-jobs/README.md, "Ara dönem").

Bir kontrol bile düşerse betik 1 koduyla kapanır. Parolalar .env'den okunur, ekrana yazılmaz.
"""

import io
import json
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from keycloak_token import USERS, decode_claims, read_env_value, request_token

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
COMPOSE = ["docker", "compose", "--profile", "*"]
GATEWAY = "http://127.0.0.1:8000"
PROMPT = "deniz kenarında bir deniz feneri"
PNG = b"\x89PNG\r\n\x1a\n"
# Dosya ucunun her cevapta göndermesi gereken başlıklar (services/media-jobs/README.md).
FILE_HEADERS = {
    "content-type": "image/png",
    "x-content-type-options": "nosniff",
    "content-security-policy": "sandbox; default-src 'none'",
}

# chat konteynerinin içinde çalışır. chat'in servis token'ı ve media-jobs'un adresi orada hazır.
# Metin argüman olarak gelir, hiçbir yere yazılmaz.
PROBE = """
import asyncio, json, os, sys, uuid
import httpx2

workspace_id, user_id, prompt = sys.argv[1:4]
jobs = "http://media-jobs:8000/internal/jobs"

async def main():
    async with httpx2.AsyncClient(timeout=30) as http:
        form = {
            "grant_type": "client_credentials", "client_id": "chat",
            "client_secret": os.environ["KEYCLOAK_CHAT_CLIENT_SECRET"],
        }
        url = os.environ["KEYCLOAK_URL"] + "/realms/codit/protocol/openid-connect/token"
        token = (await http.post(url, data=form)).raise_for_status().json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        message_id = str(uuid.uuid4())
        body = {
            "message_id": message_id, "conversation_id": str(uuid.uuid4()),
            "workspace_id": workspace_id, "user_id": user_id, "model_id": None, "kind": "image",
            "options": {"aspect": "square", "quality": "low"},
            "prompt_bytes": len(prompt.encode()),
        }
        created = await http.post(jobs, json=body, headers=headers)
        result = {"created": created.status_code}
        if created.status_code != 201:
            result["code"] = created.json().get("code")
            print(json.dumps(result))
            return
        start = {"message_id": message_id, "prompt": prompt}
        started = await http.post(jobs + "/start", json=start, headers=headers)
        result["started"] = started.status_code
        for _ in range(60):
            job = (await http.get(f"{jobs}/by-message/{message_id}", headers=headers)).json()
            if job["status"] in ("completed", "failed"):
                break
            await asyncio.sleep(0.5)
        result["job"] = {key: job[key] for key in ("status", "error_code", "cost", "file_ids")}
    print(json.dumps(result))

asyncio.run(main())
"""


def job_problems(result: Mapping[str, Any]) -> list[str]:
    """İşin açılıp tamamlanmadığını söyler. Liste boşsa iş tamamlanmış ve tek dosyası var."""
    if result["created"] != 201:
        found = [f"createJob {result['created']} döndü ({result.get('code')})"]
        if result["created"] == 402:
            # Hoş geldin kredisinin görselde kullanılıp kullanılmayacağı henüz karara bağlanmadı.
            found.append(
                "kredi yetmedi. Panelin Kullanıcılar sayfasından test kullanıcısının çalışma "
                "alanına kredi verip tekrar dene"
            )
        return found
    found = []
    if result["started"] != 202:
        found.append(f"startJob {result['started']} döndü, 202 bekleniyordu")
    job = result["job"]
    if job["status"] != "completed":
        found.append(f"iş {job['status']} kaldı ({job['error_code']})")
    elif len(job["file_ids"]) != 1:
        found.append(f"tamamlanan işte {len(job['file_ids'])} dosya var, 1 bekleniyordu")
    return found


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


def _probe(workspace_id: str, user_id: str) -> dict[str, Any]:
    command = [*COMPOSE, "exec", "-T", "chat", "python", "-c", PROBE, workspace_id, user_id, PROMPT]
    result = subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
        command, cwd=ROOT, capture_output=True, encoding="utf-8", check=False
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "chat konteynerinde deneme çalışmadı")
    answer: dict[str, Any] = json.loads(result.stdout)
    return answer


def _download(token: str, workspace_id: str, file_id: str) -> tuple[int, dict[str, str], bytes]:
    url = f"{GATEWAY}/v1/workspaces/{workspace_id}/files/{file_id}/content"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 (yerel adres)
            headers = {name.lower(): value for name, value in response.headers.items()}
            return response.status, headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, {}, b""


def _line(ok: bool, text: str, problems: list[str]) -> bool:
    sys.stdout.write(f"{'TAMAM' if ok else 'HATA '}  {text}\n")
    for problem in problems:
        sys.stdout.write(f"       {problem}\n")
    return ok


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    password = read_env_value(ENV_FILE, "KEYCLOAK_TEST_USER_PASSWORD")
    token = request_token(USERS["kullanici"], password)
    claims = decode_claims(token)
    workspace_id, user_id = claims["wids"][0], claims["uid"]

    result = _probe(workspace_id, user_id)
    found = job_problems(result)
    if not _line(not found, "iş açıldı, başlatıldı ve görsel kaydedildi", found):
        sys.exit(1)
    [file_id] = result["job"]["file_ids"]
    status, headers, body = _download(token, workspace_id, file_id)
    found = download_problems(status, headers, body)
    ok = _line(not found, f"kullanıcı görseli indirdi ({len(body)} bayt)", found)
    # Kullanıcı başka bir çalışma alanının yolundan aynı dosyayı isterse dosya yok sayılır.
    other, _, _ = _download(token, str(uuid.uuid4()), file_id)
    wrong = [] if other == 404 else [f"başka çalışma alanının yolu {other} döndü, 404 bekleniyordu"]
    ok = _line(not wrong, "başka çalışma alanının yolundan dosya görünmüyor", wrong) and ok
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
