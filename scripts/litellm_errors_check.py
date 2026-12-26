"""LiteLLM'in hatalarını hâlâ doğru ayırdığımı dener: yanlış ad, red, çökme ve susma.

Yanlış model adında yedeğe geçilir, sağlayıcının reddettiği içerikte geçilmez. LiteLLM ikisine de
400 dönüyor. Onları LiteLLM'in kendi metninden ve başlığından ayırıyorum
(model_service/adapters/litellm_errors.py). Metin bir sürümde değişirse hata görünmez, yanlış adda
yedeğe geçilmez olur.

LiteLLM'in sürümünü değiştirince önce yeni kapsayıcıyı açıp bu betiği çalıştırırım. Sonuç TAMAM
ise aşağıdaki VERIFIED_VERSION'ı yeni sürüme çeviririm. Çevirmezsem testler kırmızı kalır.

    docker compose --profile llm up -d --wait litellm fake-provider
    uv run python scripts/litellm_errors_check.py

İstekler sahte sağlayıcıya gider, para harcanmaz.
"""

import asyncio
import io
import sys
from contextlib import aclosing

from keycloak_token import ENV_FILE, read_env_value
from model_service.adapters.litellm import LiteLLMGateway
from model_service.domain.completion import ProviderError
from model_service.domain.message import ChatMessage

VERIFIED_VERSION = "1.114.2"
GATEWAY = "http://127.0.0.1:4000"
SILENCE_SECONDS = 2.0

# LiteLLM'deki model adı ve beklenen hata türü (infra/litellm/config.yaml, infra/fake-provider).
EXPECTED = {
    "ayarda-olmayan-ad": "model_refused",
    "fake-reject": "rejected",
    "fake-reject-late": "rejected",
    "fake-error": "transient",
    "fake-silent": "interrupted",
}
# Aramalı istek başka bir uca gider, hata orada başka biçimde gelebilir.
PATHS = {"aramasız": 0, "aramalı": 2}

type Results = dict[tuple[str, str], str]


def problems(results: Results) -> list[str]:
    """Beklenenden farklı çıkan durumlar. Liste boşsa deneme geçmiştir."""
    return [
        f"{model} ({path}): beklenen {expected}, bulunan {results.get((model, path))}"
        for model, expected in EXPECTED.items()
        for path in PATHS
        if results.get((model, path)) != expected
    ]


async def ask(gateway: LiteLLMGateway, model: str, max_searches: int) -> str:
    """Hatanın türü. Cevap geldiyse "answered"."""
    messages = [ChatMessage("user", "deneme")]
    stream = gateway.stream(model, "", messages, 50, None, max_searches, False, SILENCE_SECONDS)
    try:
        async with aclosing(stream):
            async for _ in stream:
                pass
    except ProviderError as error:
        return error.kind
    return "answered"


async def run(key: str) -> Results:
    gateway = LiteLLMGateway(GATEWAY, key)
    try:
        return {
            (model, path): await ask(gateway, model, searches)
            for model in EXPECTED
            for path, searches in PATHS.items()
        }
    finally:
        await gateway.aclose()


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    results = asyncio.run(run(read_env_value(ENV_FILE, "LITELLM_MODEL_KEY")))
    for (model, path), kind in results.items():
        print(f"{model} ({path}): {kind}")  # noqa: T201 (betiğin çıktısı)
    found = problems(results)
    if found:
        raise SystemExit("SORUN VAR\n" + "\n".join(found))
    print("TAMAM")  # noqa: T201 (betiğin çıktısı)


if __name__ == "__main__":
    main()
