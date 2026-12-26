"""Kullanım tablolarının kuralları: veritabanı bozuk kaydı kendisi reddediyor mu?

Kurallar services/usage/SCHEMA.md dosyasında. Testler migration'ları gerçek
PostgreSQL'e uygular, yani tables.py'yi değil canlıda çalışacak şemayı dener.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, insert
from sqlalchemy.exc import IntegrityError

from usage_service.adapters.tables import usage_daily, usage_records

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"
TOKENS = {
    "input_tokens": 1200,
    "output_tokens": 350,
    "input_per_mtok": 300_000_000,
    "output_per_mtok": 1_500_000_000,
}
NO_TOKENS = dict.fromkeys(TOKENS)
IMAGE = NO_TOKENS | {"source": "media", "unit": "image", "unit_count": 2, "unit_price": 4_000_000}
SEARCH = {"web_search_calls": 1, "web_search_cost": 800_000, "web_search_per_call": 800_000}
FAILED = {"status": "failed", "error_code": "timeout"}
# Parçalar da eksi, yoksa kayıt "parça maliyeti geçemez" kuralına da takılırdı.
NEGATIVE_COST = {"cost": -1, "platform_cost": -1, "estimated_cost": -1}
ADMIN = {
    "source": "admin",
    "purpose": "try",
    "workspace_id": uuid.UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"),
    "user_id": None,
}
TRIAL = {"workspace_id": None, "user_id": None, "trial_session_id": uuid.uuid4()}

FALLBACK = {
    "platform_cost": 100,
    "fallback_from_model_id": uuid.uuid4(),
    "fallback_from_cost": 100,
}


@pytest.fixture
def connection(monkeypatch: pytest.MonkeyPatch, empty_database_url: str) -> Iterator[Connection]:
    monkeypatch.setenv("USAGE_DATABASE_URL", empty_database_url)
    command.upgrade(Config(toml_file=PYPROJECT), "head")
    engine = create_engine(empty_database_url)
    with engine.connect() as connection:
        yield connection
    engine.dispose()


def _add_record(connection: Connection, **changes: Any) -> None:
    values = {
        "id": uuid.uuid4(),
        "source": "chat",
        "ref_id": uuid.uuid4(),
        "workspace_id": uuid.uuid4(),
        "user_id": uuid.uuid4(),
        "model_id": uuid.uuid4(),
        "status": "completed",
        **TOKENS,
        "cost": 885_000,
        "platform_cost": 0,
        "estimated_cost": 0,
        "cost_notes": [],
        "occurred_at": datetime(2026, 12, 10, 9, 32, tzinfo=UTC),
    }
    connection.execute(insert(usage_records).values(values | changes))


def _add_day(connection: Connection, **changes: Any) -> None:
    values = {
        "id": uuid.uuid4(),
        "usage_date": date(2026, 12, 10),
        "workspace_id": uuid.uuid4(),
        "model_id": uuid.uuid4(),
        "request_count": 3,
        "failed_count": 1,
        "input_tokens": 2400,
        "output_tokens": 700,
        "unit_count": 0,
        "total_cost": 1_000_000,
        "platform_cost": 115_000,
        "estimated_cost": 0,
        "unknown_cost_count": 0,
    }
    connection.execute(insert(usage_daily).values(values | changes))


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({}, id="uye_cevabi"),
        pytest.param(TRIAL, id="ucretsiz_deneme"),
        pytest.param(FAILED | NO_TOKENS | {"cost": 0}, id="saglayiciya_ulasmayan_hata"),
        pytest.param(FAILED | {"cost": 16_500}, id="saglayicinin_ucret_aldigi_hata"),
        pytest.param(FAILED | NO_TOKENS | {"model_id": None}, id="model_secilmeden_hata"),
        pytest.param(IMAGE, id="gorsel"),
        pytest.param(SEARCH, id="aramali_cevap"),
        pytest.param(FALLBACK, id="yedege_gecilen_cevap"),
        pytest.param(FAILED | NO_TOKENS | SEARCH, id="aramadan_sonra_hata"),
        pytest.param({"cost_notes": ["yeni_bir_not"]}, id="taninmayan_not"),
        pytest.param(ADMIN, id="yonetici_denemesi"),
        pytest.param(ADMIN | {"purpose": "eval"}, id="soru_seti"),
        pytest.param(ADMIN | {"purpose": "route"}, id="gorsel_karari"),
        pytest.param(ADMIN | {"purpose": "summary"}, id="sohbet_ozeti"),
        pytest.param(ADMIN | NO_TOKENS, id="sayisi_gelmeyen_deneme"),
    ],
)
def test_gecerli_kayit_yazilir(connection: Connection, changes: dict[str, Any]) -> None:
    _add_record(connection, **changes)


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        pytest.param({"source": "billing"}, "source", id="kaynak_bilinmiyor"),
        pytest.param({"status": "cancelled"}, "status", id="durum_bilinmiyor"),
        pytest.param({"workspace_id": None}, "owner", id="sahibi_yok"),
        pytest.param({"source": "admin", "purpose": "try"}, "admin", id="deneme_ama_uyenin_alani"),
        pytest.param(
            ADMIN | {"source": "chat", "purpose": None}, "admin", id="yonetici_alani_ama_cevap"
        ),
        pytest.param(
            TRIAL | {"source": "admin", "purpose": "try"}, "admin", id="deneme_ama_misafirin"
        ),
        pytest.param(ADMIN | {"input_tokens": None}, "quantity", id="denemede_grup_yarim"),
        pytest.param(ADMIN | {"purpose": None}, "purpose", id="denemenin_nedeni_yok"),
        pytest.param(ADMIN | {"purpose": "test"}, "purpose", id="neden_bilinmiyor"),
        pytest.param({"purpose": "eval"}, "purpose", id="cevapta_neden_var"),
        pytest.param({"model_id": None}, "model", id="basarili_ama_modeli_yok"),
        pytest.param({"status": "failed"}, "error_code", id="hata_ama_kodu_yok"),
        pytest.param({"error_code": "timeout"}, "error_code", id="basarili_ama_hata_kodu_var"),
        pytest.param({"selection_mode": "router"}, "selection_mode", id="secim_bilinmiyor"),
        pytest.param({"finish_reason": "bitti"}, "finish_reason", id="bitis_bilinmiyor"),
        pytest.param(IMAGE | {"unit": "page"}, "unit", id="birim_bilinmiyor"),
        pytest.param(NO_TOKENS, "quantity", id="basarili_ama_olcusu_yok"),
        pytest.param({"output_per_mtok": None}, "quantity", id="token_grubu_eksik"),
        pytest.param(IMAGE | {"unit_price": None}, "quantity", id="birim_grubu_eksik"),
        pytest.param(IMAGE | TOKENS, "quantity", id="hem_token_hem_birim"),
        pytest.param(FAILED | {"input_tokens": None}, "quantity", id="hatada_grup_yarim"),
        pytest.param(NEGATIVE_COST, "not_negative", id="eksi_maliyet"),
        pytest.param({"cached_input_tokens": -1}, "not_negative", id="eksi_token"),
        pytest.param({"reasoning_tokens": -1}, "not_negative", id="eksi_dusunme"),
        pytest.param({"platform_cost": -1}, "not_negative", id="eksi_platform_gideri"),
        pytest.param({"platform_cost": 885_001}, "platform_cost", id="gider_maliyetten_cok"),
        pytest.param({"estimated_cost": 885_001}, "estimated_cost", id="tahmin_maliyetten_cok"),
        pytest.param(SEARCH | {"web_search_cost": 885_001}, "web_search", id="arama_tutardan_cok"),
        pytest.param(SEARCH | {"web_search_per_call": None}, "web_search", id="arama_fiyatsiz"),
        pytest.param({"web_search_calls": -1}, "web_search", id="eksi_arama"),
        pytest.param(
            FALLBACK | {"fallback_from_cost": 101},
            "fallback_from_cost",
            id="ilk_model_giderden_cok",
        ),
        pytest.param(
            FALLBACK | {"fallback_from_model_id": None}, "fallback_from_cost", id="ilk_model_yok"
        ),
        pytest.param({"fallback_from_cost": -1}, "fallback_from_cost", id="eksi_ilk_model"),
    ],
)
def test_bozuk_kayit_reddedilir(connection: Connection, changes: dict[str, Any], rule: str) -> None:
    with pytest.raises(IntegrityError, match=f'"ck_tbl_usage_records_{rule}"'):
        _add_record(connection, **changes)


@pytest.mark.parametrize("column", ["platform_cost", "estimated_cost", "cost_notes"])
def test_tutarin_kesin_olup_olmadigini_yazmayan_kayit_reddedilir(
    connection: Connection, column: str
) -> None:
    # Güncellenmemiş bir worker tutarı sessizce "kesin" yazamaz.
    with pytest.raises(IntegrityError, match=f'"{column}"'):
        _add_record(connection, **{column: None})


def test_ayni_mesaj_iki_kez_kaydedilemez(connection: Connection) -> None:
    message_id = uuid.uuid4()
    _add_record(connection, ref_id=message_id)
    # Aynı kimlik başka bir kaynakta (medya işi) başka bir şeydir.
    _add_record(connection, ref_id=message_id, **IMAGE)

    with pytest.raises(IntegrityError, match="uq_tbl_usage_records"):
        _add_record(connection, ref_id=message_id)


@pytest.mark.parametrize(
    "key",
    [
        pytest.param({"workspace_id": uuid.uuid4(), "model_id": uuid.uuid4()}, id="uye"),
        pytest.param({"workspace_id": None, "model_id": uuid.uuid4()}, id="deneme"),
        pytest.param({"workspace_id": uuid.uuid4(), "model_id": None}, id="modelsiz_hata"),
    ],
)
def test_gun_alan_ve_model_icin_tek_ozet_satiri_olur(
    connection: Connection, key: dict[str, Any]
) -> None:
    _add_day(connection, **key)
    _add_day(connection, **key, usage_date=date(2026, 12, 11))

    with pytest.raises(IntegrityError, match="uq_tbl_usage_daily"):
        _add_day(connection, **key)


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        pytest.param({"failed_count": 4}, "failed_count", id="hata_istekten_cok"),
        pytest.param({"platform_cost": 1_000_001}, "platform_cost", id="gider_toplamdan_cok"),
        pytest.param({"estimated_cost": 1_000_001}, "estimated_cost", id="tahmin_toplamdan_cok"),
        pytest.param({"unknown_cost_count": 4}, "unknown_cost_count", id="bilinmeyen_cok"),
        pytest.param({"output_tokens": -1}, "not_negative", id="eksi_sayi"),
    ],
)
def test_bozuk_ozet_reddedilir(connection: Connection, changes: dict[str, Any], rule: str) -> None:
    with pytest.raises(IntegrityError, match=f'"ck_tbl_usage_daily_{rule}"'):
        _add_day(connection, **changes)
