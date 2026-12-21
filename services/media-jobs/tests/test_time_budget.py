"""Sürelerin birbirine yetmesi. Değerler koddan, compose.yaml'dan ve Dockerfile'dan okunur.

Bir süre değişince başka bir süre yetmez hale gelirse burası kırılır: kapanışta görsel
kaydedilmeden konteyner öldürülür ya da süpürme hâlâ çalışan bir işi kapatır.
"""

import json
import re
from pathlib import Path

import yaml

from media_jobs_service.adapters.litellm_images import READ_SECONDS
from media_jobs_service.adapters.s3_file_store import STORAGE_WORST_SECONDS
from media_jobs_service.application.image_generation import GeneratorLimits
from media_jobs_service.application.sweeps import INTERRUPTED_AFTER, TURN_SECONDS

ROOT = Path(__file__).resolve().parents[3]
# Sürelerin arasında bırakılan pay: log'a yazma, bağlantıların kapanması, saat farkı.
PAY = 5.0
LIMITS = GeneratorLimits()


def _grace(service: str) -> float:
    """compose'daki stop_grace_period: Docker bu kadar bekler, sonra süreci öldürür."""
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    value = compose["services"][service]["stop_grace_period"]
    match = re.fullmatch(r"(\d+)s", value)
    assert match, f"{service}: stop_grace_period saniye olarak yazılmalı, {value!r} değil"
    return float(match.group(1))


def _uvicorn_graceful() -> float:
    """Dockerfile'daki --timeout-graceful-shutdown: uvicorn HTTP isteklerini bu kadar bekler."""
    dockerfile = (ROOT / "services" / "media-jobs" / "Dockerfile").read_text(encoding="utf-8")
    [line] = [line for line in dockerfile.splitlines() if line.startswith("CMD [")]
    command = json.loads(line.removeprefix("CMD "))
    return float(command[command.index("--timeout-graceful-shutdown") + 1])


def test_kapanista_gorevler_konteyner_oldurulmeden_biter() -> None:
    # Önce HTTP boşalır, sağlayıcıyı bekleyen görsellere pencere tanınır, sonra görevler kayıt
    # için bekler, yetişmeyenler iptal edilir.
    total = (
        _uvicorn_graceful()
        + LIMITS.shutdown_provider
        + LIMITS.shutdown_save
        + LIMITS.shutdown_cancel
        + PAY
    )
    assert total < _grace("media-jobs")


def test_pencerenin_sonunda_gelen_gorsel_kaydedilebilir() -> None:
    # Görsel pencere biterken gelirse depoya yazma, kendi en kötü süresi ve kayda kalan pay
    # sığmazsa hiç başlamaz (media.no_time_to_store): sağlayıcının ücreti ödenmiş olur.
    assert LIMITS.storage_worst + LIMITS.db_reserve <= LIMITS.shutdown_save


def test_kapanista_suren_depo_cagrisi_kaydin_suresine_sigar() -> None:
    # Kapanış başladığında yazılmakta olan görsel, completed yazısına yetişir.
    assert LIMITS.storage_worst + LIMITS.db_attempt <= LIMITS.shutdown_save


def test_saglayicidan_sonra_kayda_yer_kalir() -> None:
    # Sağlayıcının süresi işin son tarihinden save_budget kadar önce biter.
    assert LIMITS.storage_worst + LIMITS.db_reserve <= LIMITS.save_budget
    assert LIMITS.provider_timeout + LIMITS.storage_worst + LIMITS.db_reserve <= LIMITS.deadline


def test_saglayicinin_okuma_siniri_uygulamanin_suresinden_once_dolmaz() -> None:
    # Önce dolsaydı uygulamanın timeout'u yerine ReadTimeout gelirdi, sonuç interrupted olurdu.
    assert LIMITS.deadline < READ_SECONDS


def test_supurme_calisan_isi_kapatmaz() -> None:
    # İş en geç son tarihinde, son veritabanı denemesiyle kapanır.
    last_write = LIMITS.deadline + LIMITS.db_attempt
    assert last_write < INTERRUPTED_AFTER.total_seconds() - PAY


def test_worker_kapanista_suren_turunu_bitirir() -> None:
    # Durma sinyali süren turu kesmez. Tur kendi süresinde biter, son silme çağrısı da onun içinde.
    grace = _grace("media-jobs-worker")
    assert grace > STORAGE_WORST_SECONDS + PAY
    assert grace >= TURN_SECONDS + PAY
