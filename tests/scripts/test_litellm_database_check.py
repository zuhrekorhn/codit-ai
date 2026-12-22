"""LiteLLM'in sürümü, veritabanına mesaj yazmadığı denenmeden değişemez."""

from pathlib import Path

import litellm_database_check as script
import yaml

ROOT = Path(__file__).parents[2]
MESSAGE = "a1b2c3"
SECRET = "sk-d4e5f6"
CLEAN = """COPY public."LiteLLM_CredentialsTable" (credential_name, credential_values) FROM stdin;
kontrol\t{"api_key": "sifreli"}
\\.
COPY public."LiteLLM_SpendLogs" (request_id, messages) FROM stdin;
\\.
COPY public."LiteLLM_DailyGatewayRequests" (date, route) FROM stdin;
2026-12-22\t/chat/completions
\\.
"""


def _table(name: str, row: str) -> str:
    return f'COPY public."{name}" (a) FROM stdin;\n{row}\n\\.\n'


def test_calisan_surum_denenmis_surumdur() -> None:
    # Kırmızıysa önce scripts/litellm_database_check.py çalıştırılır, sonra sürüm değişir.
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    image = compose["services"]["litellm"]["image"]

    assert image.rpartition(":")[2] == script.VERIFIED_VERSION


def test_sifreli_anahtar_ve_istek_sayaci_gecer() -> None:
    assert script.problems(CLEAN, "log", MESSAGE, SECRET) == []


def test_veritabanindaki_metin_ve_acik_anahtar_yazilir() -> None:
    text = CLEAN + _table("LiteLLM_AuditLog", f"{MESSAGE} {SECRET}")

    assert len(script.problems(text, "log", MESSAGE, SECRET)) == 2


def test_logdaki_metin_ve_acik_anahtar_yazilir() -> None:
    assert len(script.problems(CLEAN, f"{MESSAGE} {SECRET}", MESSAGE, SECRET)) == 2


def test_istek_kaydi_metin_tasimasa_da_sorundur() -> None:
    for name in ("LiteLLM_SpendLogs", "LiteLLM_ErrorLogs", "LiteLLM_DailyUserSpend"):
        found = script.problems(CLEAN + _table(name, "1"), "log", MESSAGE, SECRET)
        assert found == [f"{name} tablosuna 1 satır yazılmış"]


def test_anahtar_hic_kaydedilmediyse_sonuc_gecerli_sayilmaz() -> None:
    assert len(script.problems("", "log", MESSAGE, SECRET)) == 1
