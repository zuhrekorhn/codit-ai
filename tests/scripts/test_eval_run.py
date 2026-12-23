"""scripts/eval_run.py betiğinin testleri. LiteLLM'in yerinde sahte bir sunucu var."""

import asyncio
import importlib.util
import json
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx2
import pytest
from meter import Meter
from model_service.domain.pricing import TokenPrice
from model_service.domain.system_prompt import SystemPrompt

ROOT = Path(__file__).parents[2]


def _load_script() -> ModuleType:
    path = ROOT / "scripts" / "eval_run.py"
    spec = importlib.util.spec_from_file_location("eval_run", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = _load_script()

# Giriş 1 dolar, çıkış 10 dolar (1 milyon token için, USD mikro-cent).
PRICE = TokenPrice(100_000_000, 1_000_000_000, None, None, datetime(2026, 1, 1, tzinfo=UTC))
TARGET = script.Target("gpt-x", "openai/gpt-x", PRICE, "low", SystemPrompt("v3", "Kısa yaz."))
QUESTION = {"id": "own-1", "scoring": "blind", "source": "own", "prompt": "Merhaba"}
MESSAGES = script.messages_for(QUESTION, TARGET)


def _stream(*chunks: dict[str, Any]) -> httpx2.Response:
    lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    return httpx2.Response(200, text="".join([*lines, "data: [DONE]\n\n"]))


def _answer(text: str = "Selam") -> httpx2.Response:
    usage = {
        "prompt_tokens": 1000,
        "completion_tokens": 100,
        "completion_tokens_details": {"reasoning_tokens": 60},
    }
    return _stream(
        {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": usage},
    )


def _run(
    tmp_path: Path,
    handler: Callable[[httpx2.Request], httpx2.Response],
    questions: list[dict[str, Any]],
    budget: int = 10**9,
) -> list[dict[str, Any]]:
    meter = Meter("Deneme", budget, folder=tmp_path / "measurements", send=lambda _: None)
    output = tmp_path / "set" / "model_low.jsonl"
    target = TARGET

    async def ask() -> None:
        transport = httpx2.MockTransport(handler)
        async with httpx2.AsyncClient(base_url="http://litellm", transport=transport) as http:
            await script.ask_all(http, target, questions, output, meter, parallel=1)

    asyncio.run(ask())
    return list(script.read_lines(output))


def test_istek_secilen_sistem_promptunu_ve_dusunme_ayarini_tasir() -> None:
    body = script.request_body(MESSAGES, TARGET)

    assert body["messages"][0] == {"role": "system", "content": "Kısa yaz."}
    assert body["messages"][1] == {"role": "user", "content": "Merhaba"}
    assert body["reasoning_effort"] == "low"
    assert body["model"] == "openai/gpt-x"


def test_cevap_maliyeti_ve_dusunme_tokeniyle_kaydedilir(tmp_path: Path) -> None:
    [line] = _run(tmp_path, lambda _: _answer("Selam"), [QUESTION])

    assert line["id"] == "own-1"
    assert line["answer"] == "Selam"
    assert line["finish_reason"] == "stop"
    assert line["reasoning_tokens"] == 60
    # 1000 giriş x 1 $ + 100 çıkış x 10 $ = 0,002 dolar = 200.000 mikro-cent
    assert line["cost"] == 200_000
    assert line["first_text_ms"] <= line["total_ms"]


def test_cevaplanan_soru_ikinci_kez_sorulmaz(tmp_path: Path) -> None:
    calls: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return _answer()

    _run(tmp_path, handler, [QUESTION])
    _run(tmp_path, handler, [QUESTION])

    assert len(calls) == 1


def test_hata_veren_soru_yeniden_sorulabilir(tmp_path: Path) -> None:
    replies = iter([httpx2.Response(503), _answer()])

    _run(tmp_path, lambda _: next(replies), [QUESTION])
    lines = _run(tmp_path, lambda _: next(replies), [QUESTION])

    assert [line.get("error") for line in lines] == ["503", None]


def test_reddedilen_istek_harcama_sayilmaz(tmp_path: Path) -> None:
    [line] = _run(tmp_path, lambda _: httpx2.Response(400), [QUESTION])

    assert line["cost"] == 0


def test_yarida_kopan_cevap_en_pahali_haliyle_sayilir(tmp_path: Path) -> None:
    """Sağlayıcı ücret almış olabilir ama token sayısı gelmedi. Sınır az saymasın."""
    cut = _stream({"choices": [{"delta": {"content": "Sel"}, "finish_reason": None}]})

    [line] = _run(tmp_path, lambda _: cut, [QUESTION])

    assert line["error"] == "unfinished"
    assert line["cost"] == script.worst_cost(MESSAGES, PRICE)


def test_sinira_gelince_yeni_soru_sorulmaz(tmp_path: Path) -> None:
    questions = [{**QUESTION, "id": f"own-{number}"} for number in range(5)]
    # İlk isteğe ve ondan sonra en pahalı haliyle bir isteğe daha yer var, üçüncüye yok.
    budget = script.worst_cost(MESSAGES, PRICE) + 200_000

    lines = _run(tmp_path, lambda _: _answer(), questions, budget)

    assert len(lines) == 2


def test_yarim_kalan_sinavin_eski_harcamasi_da_sinira_sayilir(tmp_path: Path) -> None:
    other = {**QUESTION, "id": "own-2"}
    worst = script.worst_cost(MESSAGES, PRICE)

    _run(tmp_path, lambda _: _answer(), [QUESTION], budget=worst)
    lines = _run(tmp_path, lambda _: _answer(), [QUESTION, other], budget=worst)

    assert [line["id"] for line in lines] == ["own-1"]
    assert script.spent(tmp_path) == 200_000


def test_sahte_modelin_tutari_harcama_sayilmaz(tmp_path: Path) -> None:
    """Akışı denemek için sahte modellerin de katalogda fiyatı var, ama para harcamıyorlar."""
    fake = tmp_path / "set" / "fake-chat_none.jsonl"
    fake.parent.mkdir()
    fake.write_text(json.dumps({"id": "own-1", "cost": 900}) + "\n", encoding="utf-8")

    assert script.spent(tmp_path) == 0


def test_deneme_sorulari_kaynaklara_esit_dagilir() -> None:
    questions = script.load_questions("tr-general-v1")

    picked = script.sample(questions, 12)

    assert set(Counter(question["source"] for question in picked).values()) == {2}
    assert picked == script.sample(questions, 12)


@pytest.mark.parametrize(("cost", "text"), [(0, "0,0000 $"), (123_450_000, "1,2345 $")])
def test_tutar_dolar_olarak_yazilir(cost: int, text: str) -> None:
    assert script.dollars(cost) == text


def test_cevap_satiri_kullanilan_surumu_yazar(tmp_path: Path) -> None:
    lines = _run(tmp_path, lambda _: _answer(), [QUESTION])

    assert lines[0]["system_prompt_version"] == "v3"


@pytest.mark.parametrize(
    ("version", "name"), [("v1", "gpt-x_low.jsonl"), ("v3", "gpt-x_low_v3.jsonl")]
)
def test_v1_disindaki_surumler_kendi_dosyasina_yazilir(version: str, name: str) -> None:
    target = script.Target("gpt-x", "openai/gpt-x", PRICE, "low", SystemPrompt(version, "a"))

    assert script.result_name(target) == name
