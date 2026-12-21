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


def _result(**job: Any) -> dict[str, Any]:
    done = {"status": "completed", "error_code": None, "cost": 833_000, "file_ids": [FILE_ID]}
    return {"created": 201, "started": 202, "job": done | job}


def test_tamamlanan_tek_dosyali_is_sorunsuzdur() -> None:
    assert script.job_problems(_result()) == []


def test_kapanmayan_ya_da_hatayla_biten_is_kodlariyla_yazilir() -> None:
    assert script.job_problems(_result(status="running", file_ids=[])) == [
        "iş running kaldı (None)"
    ]
    assert script.job_problems(_result(status="failed", error_code="save_failed")) == [
        "iş failed kaldı (save_failed)"
    ]


def test_iki_kez_baslatilan_ya_da_fazla_dosyali_is_sorunludur() -> None:
    result = _result(file_ids=[FILE_ID, str(uuid.uuid4())]) | {"started": 200}

    assert script.job_problems(result) == [
        "startJob 200 döndü, 202 bekleniyordu",
        "tamamlanan işte 2 dosya var, 1 bekleniyordu",
    ]


def test_kredi_yetmezse_ne_yapilacagi_soylenir() -> None:
    found = script.job_problems({"created": 402, "code": "insufficient_credit"})

    assert found[0] == "createJob 402 döndü (insufficient_credit)"
    assert "kredi" in found[1]


def test_baska_red_kodu_oldugu_gibi_yazilir() -> None:
    assert script.job_problems({"created": 429, "code": "daily_limit"}) == [
        "createJob 429 döndü (daily_limit)"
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


def test_chat_konteynerindeki_deneme_gecerli_python() -> None:
    compile(script.PROBE, "probe", "exec")
