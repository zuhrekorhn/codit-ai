"""Katalog tablolarının kuralları: veritabanı bozuk kaydı kendisi reddediyor mu?

Kurallar services/model/SCHEMA.md dosyasında. Testler migration'ları gerçek
PostgreSQL'e uygular, yani tables.py'yi değil canlıda çalışacak şemayı dener.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from model_service.adapters.tables import (
    audit_logs,
    model_image_options,
    model_prices,
    models,
    routing_rules,
)

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"
ADMIN = uuid.uuid4()
IMAGE = {"kind": "image", "context_window": None, "max_output_tokens": None}
NO_TOKEN_PRICE = {"input_per_mtok": None, "output_per_mtok": None}
LONG = {
    "long_above_tokens": 272_000,
    "long_input_per_mtok": 600_000_000,
    "long_output_per_mtok": 2_250_000_000,
}


@pytest.fixture
def connection(monkeypatch: pytest.MonkeyPatch, empty_database_url: str) -> Iterator[Connection]:
    monkeypatch.setenv("MODEL_DATABASE_URL", empty_database_url)
    command.upgrade(Config(toml_file=PYPROJECT), "head")
    engine = create_engine(empty_database_url)
    with engine.connect() as connection:
        yield connection
    engine.dispose()


def _add_model(connection: Connection, code: str = "claude-sonnet", **changes: Any) -> uuid.UUID:
    model_id = uuid.uuid4()
    values = {
        "id": model_id,
        "code": code,
        "display_name": "Claude Sonnet",
        "provider": "anthropic",
        "gateway": "litellm",
        "gateway_model_name": code,
        "kind": "text",
        "capabilities": ["tools"],
        "context_window": 200_000,
        "max_output_tokens": 4_096,
        "status": "active",
    }
    connection.execute(insert(models).values(values | changes))
    return model_id


def _add_price(connection: Connection, model_id: uuid.UUID, **changes: Any) -> None:
    values = {
        "id": uuid.uuid4(),
        "model_id": model_id,
        "input_per_mtok": 300_000_000,
        "output_per_mtok": 1_500_000_000,
        "valid_from": datetime(2026, 12, 1, tzinfo=UTC),
        "created_by": ADMIN,
    }
    connection.execute(insert(model_prices).values(values | changes))


def _add_image_option(connection: Connection, model_id: uuid.UUID, **changes: Any) -> None:
    values = {
        "model_id": model_id,
        "aspect": "square",
        "quality": "low",
        "width": 1024,
        "height": 1024,
        "expected_output_tokens": 824,
        "measured": True,
        "updated_by": ADMIN,
    }
    connection.execute(insert(model_image_options).values(values | changes))


def _add_rule(
    connection: Connection, primary: uuid.UUID, fallback: uuid.UUID | None = None
) -> None:
    connection.execute(
        insert(routing_rules).values(
            id=uuid.uuid4(),
            task_type="default",
            primary_model_id=primary,
            fallback_model_id=fallback,
            updated_by=ADMIN,
        )
    )


def test_metin_ve_gorsel_modeli_fiyatiyla_kaydedilir(connection: Connection) -> None:
    text_model = _add_model(connection)
    image_model = _add_model(connection, "flux", **IMAGE)
    _add_price(connection, text_model, cache_read_per_mtok=30_000_000)
    _add_price(connection, text_model, **LONG, valid_from=datetime(2026, 12, 2, tzinfo=UTC))
    _add_price(connection, image_model, **NO_TOKEN_PRICE, unit="image", unit_price=4_000_000)

    assert len(connection.execute(select(model_prices)).all()) == 3


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        ({"provider": "baska"}, "ck_tbl_models_provider"),
        ({"gateway": "baska"}, "ck_tbl_models_gateway"),
        ({"kind": "audio"}, "ck_tbl_models_kind"),
        ({"status": "silindi"}, "ck_tbl_models_status"),
        ({"status": "inactive"}, "ck_tbl_models_deactivated_at"),
        ({"context_window": None}, "ck_tbl_models_token_limits"),
        ({"max_output_tokens": None}, "ck_tbl_models_token_limits"),
        ({"max_output_tokens": 0}, "ck_tbl_models_token_limits"),
        ({"max_output_tokens": 200_000}, "ck_tbl_models_token_limits"),
        (IMAGE | {"max_output_tokens": 4_096}, "ck_tbl_models_token_limits"),
        ({"reasoning_effort": "high"}, "ck_tbl_models_reasoning_effort"),
        (IMAGE | {"reasoning_effort": "none"}, "ck_tbl_models_reasoning_effort"),
    ],
)
def test_bozuk_model_reddedilir(connection: Connection, changes: dict[str, Any], rule: str) -> None:
    with pytest.raises(IntegrityError, match=rule):
        _add_model(connection, **changes)


def test_ayni_kod_iki_modele_verilemez(connection: Connection) -> None:
    _add_model(connection)

    with pytest.raises(IntegrityError, match="uq_tbl_models_code"):
        _add_model(connection, gateway_model_name="baska")


def test_gecitteki_ayni_model_iki_kez_eklenemez(connection: Connection) -> None:
    _add_model(connection)

    with pytest.raises(IntegrityError, match="uq_tbl_models_gateway"):
        _add_model(connection, "baska", gateway_model_name="claude-sonnet")


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        (NO_TOKEN_PRICE, "ck_tbl_model_prices_token_or_unit"),
        ({"output_per_mtok": None}, "ck_tbl_model_prices_token_or_unit"),
        ({"unit": "image", "unit_price": 1}, "ck_tbl_model_prices_token_or_unit"),
        (
            NO_TOKEN_PRICE | {"unit": "image", "unit_price": 1, "cache_read_per_mtok": 1},
            "ck_tbl_model_prices_token_or_unit",
        ),
        (NO_TOKEN_PRICE | {"unit": "page", "unit_price": 1}, "ck_tbl_model_prices_unit"),
        ({"input_per_mtok": -1}, "ck_tbl_model_prices_not_negative"),
        ({"cache_write_per_mtok": -1}, "ck_tbl_model_prices_not_negative"),
        (LONG | {"long_above_tokens": None}, "ck_tbl_model_prices_long_input"),
        (LONG | {"long_input_per_mtok": None}, "ck_tbl_model_prices_long_input"),
        (LONG | {"long_output_per_mtok": None}, "ck_tbl_model_prices_long_input"),
        ({"long_cache_read_per_mtok": 1}, "ck_tbl_model_prices_long_input"),
        (
            NO_TOKEN_PRICE | LONG | {"unit": "image", "unit_price": 1},
            "ck_tbl_model_prices_long_input",
        ),
        ({"web_search_per_call": -1}, "ck_tbl_model_prices_web_search"),
        (
            NO_TOKEN_PRICE | {"unit": "image", "unit_price": 1, "web_search_per_call": 1},
            "ck_tbl_model_prices_web_search",
        ),
        (LONG | {"long_above_tokens": 0}, "ck_tbl_model_prices_long_not_negative"),
        (LONG | {"long_cache_write_per_mtok": -1}, "ck_tbl_model_prices_long_not_negative"),
    ],
)
def test_bozuk_fiyat_reddedilir(connection: Connection, changes: dict[str, Any], rule: str) -> None:
    model_id = _add_model(connection)

    with pytest.raises(IntegrityError, match=rule):
        _add_price(connection, model_id, **changes)


def test_ayni_anda_baslayan_iki_fiyat_olamaz(connection: Connection) -> None:
    model_id = _add_model(connection)
    _add_price(connection, model_id)

    with pytest.raises(IntegrityError, match="uq_tbl_model_prices_model_id"):
        _add_price(connection, model_id, input_per_mtok=1)


def test_gorev_turunun_tek_kurali_olur(connection: Connection) -> None:
    model_id = _add_model(connection)
    _add_rule(connection, model_id)

    with pytest.raises(IntegrityError, match="uq_tbl_routing_rules_task_type"):
        _add_rule(connection, model_id)


def test_model_kendisinin_yedegi_olamaz(connection: Connection) -> None:
    model_id = _add_model(connection)

    with pytest.raises(IntegrityError, match="ck_tbl_routing_rules_fallback"):
        _add_rule(connection, model_id, fallback=model_id)


def test_gorsel_modelinin_boyut_tablosu_kaydedilir(connection: Connection) -> None:
    model_id = _add_model(connection, "gpt-image", provider="openai", **IMAGE)
    _add_image_option(connection, model_id)
    _add_image_option(connection, model_id, aspect="landscape", width=1536, height=1024)
    _add_image_option(
        connection, model_id, aspect="portrait", width=1024, height=1536, measured=False
    )

    rows = connection.execute(select(model_image_options.c.kind)).scalars().all()
    assert rows == ["image", "image", "image"]


def test_boyut_tablosu_yalnizca_gorsel_modeline_yazilir(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="fk_tbl_model_image_options_model_id_kind"):
        _add_image_option(connection, _add_model(connection))


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        ({"aspect": "panorama"}, "ck_tbl_model_image_options_aspect"),
        ({"quality": "high"}, "ck_tbl_model_image_options_quality"),
        ({"width": 1536}, "ck_tbl_model_image_options_shape"),
        ({"width": 0, "height": 0}, "ck_tbl_model_image_options_shape"),
        ({"aspect": "landscape"}, "ck_tbl_model_image_options_shape"),
        ({"aspect": "wide", "width": 1536}, "ck_tbl_model_image_options_shape"),
        ({"aspect": "tall", "height": 1536}, "ck_tbl_model_image_options_shape"),
        ({"aspect": "portrait", "width": 1536}, "ck_tbl_model_image_options_shape"),
        ({"expected_output_tokens": 0}, "ck_tbl_model_image_options_expected_output_tokens"),
        ({"expected_output_tokens": None}, "ck_tbl_model_image_options_measured"),
        ({"kind": "text"}, "ck_tbl_model_image_options_kind"),
    ],
)
def test_bozuk_boyut_satiri_reddedilir(
    connection: Connection, changes: dict[str, Any], rule: str
) -> None:
    model_id = _add_model(connection, "gpt-image", provider="openai", **IMAGE)

    with pytest.raises(IntegrityError, match=rule):
        _add_image_option(connection, model_id, **changes)


def test_ayni_oran_ve_kalite_iki_kez_yazilamaz(connection: Connection) -> None:
    model_id = _add_model(connection, "gpt-image", provider="openai", **IMAGE)
    _add_image_option(connection, model_id)

    with pytest.raises(IntegrityError, match="pk_tbl_model_image_options"):
        _add_image_option(connection, model_id)


def test_kural_katalogda_olmayan_modeli_gosteremez(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="fk_tbl_routing_rules_primary_model_id"):
        _add_rule(connection, uuid.uuid4())


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE tbl_audit_logs SET action = 'model.hidden'",
        "DELETE FROM tbl_audit_logs",
        "TRUNCATE tbl_audit_logs",
    ],
)
def test_denetim_kaydi_degistirilemez_ve_silinemez(connection: Connection, statement: str) -> None:
    connection.execute(
        insert(audit_logs).values(
            actor_type="user",
            actor_user_id=ADMIN,
            actor_roles=["admin"],
            action="model.created",
            target_type="model",
            target_id=str(uuid.uuid4()),
        )
    )

    with pytest.raises(DBAPIError, match="append-only"):
        connection.execute(text(statement))
