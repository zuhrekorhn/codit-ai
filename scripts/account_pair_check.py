"""Bir sağlayıcı hesabı bozukken de bütün isteklerin cevaplandığını dener.

İki sahte model var, ikisinin de LiteLLM'de iki hesabı var (infra/litellm/config.yaml):
fake-busy-pair'in bir hesabı hep 429, fake-down-pair'inki hep 503 döner. İkinci hesaplar
sağlamdır. Betik her modele 100 istek gönderir ve kaçının cevaplandığını yazar. İstekler chat'in
kullandığı uca gider, yani model servisi ve devre kesicisi de denenir. Para harcanmaz.

Önce apps ve llm profilleri açılır (infra/README.md). Sonra repo kökünden:
    uv run python scripts/account_pair_check.py
    uv run python scripts/account_pair_check.py --parallel 1   # istekler sırayla gider

Cevapsız istek varsa ya da bozuk hesaba hiç istek gitmediyse betik 1 koduyla kapanır.
Açılan devre 30 saniye açık kalır, bu yüzden iki deneme arasında yarım dakika beklenir.
"""

import argparse
import io
import json
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "--profile", "*"]
REQUESTS = 100
# Model kimlikleri services/model/model_service/seed.py dosyasındakilerle aynıdır.
PAIRS = {
    "fake-busy-pair": ("busy", "5e1d0000-0000-4000-8000-00000000000d"),
    "fake-down-pair": ("down", "5e1d0000-0000-4000-8000-00000000000f"),
}

# chat konteynerinin içinde çalışır. Servis token'ını almanın ve model'e ulaşmanın yolu orada hazır.
# Sayılan şey her isteğin sonucudur: "done", hata kodu ya da 200 dışındaki durum kodu.
PROBE = """
import asyncio, json, os, sys, uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
import httpx2

model_id, total, parallel = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])

async def ask(http, headers, slots):
    async with slots:
        body = {
            "message_id": str(uuid.uuid4()),
            "messages": [{"role": "user", "content": [{"type": "text", "text": "Merhaba"}]}],
            "selection": {
                "selection_mode": "manual", "requested_model_id": model_id,
                "primary_model_id": model_id, "fallback_model_id": None,
                "task_type": None, "classifier_version": "none",
            },
            "max_output_tokens": 100,
            "deadline_at": (datetime.now(UTC) + timedelta(minutes=1)).isoformat(),
        }
        url = os.environ["MODEL_URL"] + "/internal/completions"
        response = await http.post(url, json=body, headers=headers)
    if response.status_code != 200:
        return str(response.status_code)
    name, data = response.text.strip().split("\\n\\n")[-1].splitlines()[:2]
    if name == "event: done":
        return "done"
    return json.loads(data.removeprefix("data:")).get("code", "unknown")

async def main():
    async with httpx2.AsyncClient(timeout=90) as http:
        form = {
            "grant_type": "client_credentials", "client_id": "chat",
            "client_secret": os.environ["KEYCLOAK_CHAT_CLIENT_SECRET"],
        }
        url = os.environ["KEYCLOAK_URL"] + "/realms/codit/protocol/openid-connect/token"
        token = (await http.post(url, data=form)).raise_for_status().json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        slots = asyncio.Semaphore(parallel)
        results = await asyncio.gather(*[ask(http, headers, slots) for _ in range(total)])
    print(json.dumps(Counter(results)))

asyncio.run(main())
"""


def count_calls(log: str, model: str, account: str) -> int:
    """fake-provider'ın log'unda bir hesaba giden istekleri sayar."""
    return sum(f"{model}/{account} " in line for line in log.splitlines())


def problems(outcomes: dict[str, int], broken_calls: int) -> list[str]:
    """Denemenin neden geçmediğini söyler. Liste boşsa deneme geçmiştir."""
    found = []
    lost = {name: count for name, count in outcomes.items() if name != "done"}
    if lost:
        reasons = ", ".join(f"{name}: {count}" for name, count in sorted(lost.items()))
        found.append(f"{sum(lost.values())} istek cevapsız kaldı ({reasons})")
    if broken_calls == 0:
        # Bozuk hesap hiç seçilmediyse her isteğin cevaplanması bir şey kanıtlamaz.
        found.append("bozuk hesaba hiç istek gitmedi, deneme geçersiz")
    return found


def _run(args: Sequence[str]) -> str:
    result = subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
        args, cwd=ROOT, capture_output=True, encoding="utf-8", check=False
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or f"{' '.join(args[:4])} başarısız")
    return result.stdout


def check(model: str, parallel: int) -> bool:
    account, model_id = PAIRS[model]
    started = datetime.now(UTC).isoformat()
    probe = [*COMPOSE, "exec", "-T", "chat", "python", "-c", PROBE]
    outcomes = json.loads(_run([*probe, model_id, str(REQUESTS), str(parallel)]))
    log = _run([*COMPOSE, "logs", "--no-log-prefix", "--since", started, "fake-provider"])
    broken_calls = count_calls(log, model, account)
    found = problems(outcomes, broken_calls)
    result = "HATA " if found else "TAMAM"
    answered = f"{outcomes.get('done', 0)}/{REQUESTS} cevaplandı"
    sys.stdout.write(f"{result}  {model}: {answered}, bozuk hesaba {broken_calls} istek gitti\n")
    for problem in found:
        sys.stdout.write(f"       {problem}\n")
    return not found


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Bozuk hesapla 100 istek denemesi")
    parser.add_argument("--parallel", type=int, default=20, help="aynı anda giden istek sayısı")
    parallel = parser.parse_args().parallel
    results = [check(model, parallel) for model in PAIRS]
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
