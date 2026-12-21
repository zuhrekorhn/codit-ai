"""scripts/media_jobs_check.py betiğinin ağa ve Docker'a çıkmayan parçalarının testleri."""

import importlib.util
import sys
import uuid
from pathlib import Path
from types import ModuleType
from typing import Any

SCRIPTS = Path(__file__).parents[2] / "scripts"


def _load_script() -> ModuleType:
    # Betik yanındaki keycloak_token'ı import ediyor. Doğrudan çalışınca scripts/ zaten yolda.
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    path = SCRIPTS / "media_jobs_check.py"
    spec = importlib.util.spec_from_file_location("media_jobs_check", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = _load_script()
FILE_ID = str(uuid.uuid4())


def _pending(**changes: Any) -> dict[str, Any]:
    return {"kind": "image", "status": "pending"} | changes


def _message(**changes: Any) -> dict[str, Any]:
    done = {"status": "completed", "error_code": None, "files": [{"file_id": FILE_ID}]}
    return done | changes


def test_kabul_edilen_gorsel_istegi_sorunsuzdur() -> None:
    assert script.request_problems(201, _pending()) == []


def test_bekleyen_gorsel_olmayan_cevap_sorunludur() -> None:
    assert script.request_problems(201, _pending(kind="text", status="streaming")) == [
        "mesaj text ve streaming, bekleyen görsel bekleniyordu"
    ]


def test_kredi_yetmezse_ne_yapilacagi_soylenir() -> None:
    found = script.request_problems(402, {"code": "insufficient_credit"})

    assert found[0] == "görsel ucu 402 döndü (insufficient_credit)"
    assert "kredi" in found[1]


def test_baska_red_kodu_oldugu_gibi_yazilir() -> None:
    assert script.request_problems(429, {"code": "daily_limit"}) == [
        "görsel ucu 429 döndü (daily_limit)"
    ]


def test_tamamlanan_tek_dosyali_mesaj_sorunsuzdur() -> None:
    assert script.message_problems(_message()) == []


def test_kapanmayan_ya_da_hatayla_biten_mesaj_kodlariyla_yazilir() -> None:
    assert script.message_problems(_message(status="pending", files=[])) == [
        "mesaj pending kaldı (None)"
    ]
    assert script.message_problems(_message(status="failed", error_code="save_failed")) == [
        "mesaj failed kaldı (save_failed)"
    ]


def test_fazla_dosyali_mesaj_sorunludur() -> None:
    files = [{"file_id": FILE_ID}, {"file_id": str(uuid.uuid4())}]

    assert script.message_problems(_message(files=files)) == [
        "tamamlanan mesajda 2 dosya var, 1 bekleniyordu"
    ]


def test_indirilen_dosyanin_basliklari_ve_turu_denetlenir() -> None:
    headers = dict(script.FILE_HEADERS)

    assert script.download_problems(200, headers, script.PNG + b"...") == []
    assert script.download_problems(404, {}, b"") == ["dosya ucu 404 döndü"]
    assert script.download_problems(200, headers | {"x-content-type-options": ""}, b"GIF89a") == [
        "x-content-type-options başlığı '', 'nosniff' bekleniyordu",
        "indirilen dosya PNG değil",
    ]


def test_basliklar_dosya_ucunun_gonderdikleriyle_ayni() -> None:
    # Uç başlığını değiştirirse betik yanlış alarm verirdi.
    files = Path(__file__).parents[2] / "services/media-jobs/media_jobs_service/api/files.py"
    source = files.read_text(encoding="utf-8")
    for name, value in script.FILE_HEADERS.items():
        if name != "content-type":
            assert f'"{value}"' in source, name


def test_kalici_silme_sorgusu_yalnizca_silinmis_sohbete_dokunur() -> None:
    conversation_id = uuid.uuid4()

    sql = script.PURGE_NOW.format(conversation_id)

    assert f"id = '{conversation_id}'" in sql
    assert "deleted_at IS NOT NULL" in sql


def _credits(available: int, reserved: int = 0) -> dict[str, Any]:
    return {"available_millicredits": available, "reserved_millicredits": reserved}


def test_kredi_duser_ve_rezerv_kalmazsa_sorun_yoktur() -> None:
    assert script.credit_problems(_credits(10_000), _credits(1_670)) == []


def test_kredi_dusmez_ya_da_rezerv_kalirsa_yazilir() -> None:
    [same] = script.credit_problems(_credits(10_000), _credits(10_000))
    assert "düşmedi" in same
    [held] = script.credit_problems(_credits(10_000, 500), _credits(1_670, 900))
    assert "rezerv" in held


def _request(**changes: Any) -> dict[str, Any]:
    item = {"source": "media", "status": "completed", "cost": 833_000}
    item["occurred_at"] = "2026-12-21T10:00:05Z"
    return item | changes


def test_isin_kullanim_kaydi_tutariyla_bulunur() -> None:
    since = "2026-12-21T10:00:00Z"
    assert script.usage_problems([_request(source="chat"), _request()], since) == []


def test_kullanim_kaydi_yoksa_eskiyse_ya_da_tutarsizsa_yazilir() -> None:
    since = "2026-12-21T10:00:00Z"
    old = _request(occurred_at="2026-12-21T09:59:00Z")
    [missing] = script.usage_problems([old, _request(source="chat")], since)
    assert "kaydı" in missing
    [free] = script.usage_problems([_request(cost=0)], since)
    assert "kaydı" in free
