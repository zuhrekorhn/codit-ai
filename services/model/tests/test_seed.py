"""Başlangıç verisi: boş bir katalogda sohbetin çalışması için gereken kayıtlar."""

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from sqlalchemy import Connection, Table, create_engine, func, insert, select, update

from model_service.adapters.tables import (
    metadata,
    model_image_options,
    model_prices,
    models,
    routing_rules,
)
from model_service.seed import FAKE_IMAGE_MODEL_ID, FAKE_IMAGE_MODELS, FAKE_MODEL_ID, seed

LITELLM_CONFIG = Path(__file__).resolve().parents[3] / "infra" / "litellm" / "config.yaml"


@pytest.fixture
def connection(empty_database_url: str) -> Iterator[Connection]:
    engine = create_engine(empty_database_url)
    with engine.connect() as connection:
        metadata.create_all(connection)
        yield connection
    engine.dispose()


def _count(connection: Connection, table: Table) -> int:
    return connection.execute(select(func.count()).select_from(table)).scalar_one()


def test_metin_modelleri_gecerli_fiyatiyla_eklenir(connection: Connection) -> None:
    seed(connection)

    rows = connection.execute(
        select(models, model_prices)
        .join(model_prices, model_prices.c.model_id == models.c.id)
        .where(model_prices.c.valid_from <= func.now(), models.c.kind == "text")
    ).all()
    assert sorted(row.code for row in rows) == [
        "fake-busy-pair",
        "fake-chat",
        "fake-cut",
        "fake-detailed",
        "fake-down-pair",
        "fake-error",
        "fake-slow",
    ]
    for row in rows:
        assert row.kind == "text"
        assert (row.context_window, row.max_output_tokens) == (128_000, 4_096)
        assert row.activated_at is not None
        # 1 milyon token için giriş 3 $, çıkış 15 $.
        assert (row.input_per_mtok, row.output_per_mtok) == (300_000_000, 1_500_000_000)


def test_yalnizca_duzgun_cevap_veren_modeller_aciktir(connection: Connection) -> None:
    """Hata veren ya da yavaş akan model kullanıcının listesinde görünmemeli."""
    seed(connection)

    active = select(models.c.code).where(models.c.status == "active").order_by(models.c.code)
    assert list(connection.execute(active).scalars()) == [
        "fake-chat",
        "fake-detailed",
        "fake-image",
    ]


def test_gorsel_modeli_fiyati_olculmus_tablosu_ve_kuraliyla_eklenir(connection: Connection) -> None:
    seed(connection)

    model = connection.execute(select(models).where(models.c.id == FAKE_IMAGE_MODEL_ID)).one()
    assert (model.kind, model.gateway, model.status) == ("image", "litellm", "active")
    price = connection.execute(
        select(model_prices).where(model_prices.c.model_id == FAKE_IMAGE_MODEL_ID)
    ).one()
    # 1 milyon token için giriş 5 $, çıkış 30 $. Görselde önbellek fiyatı olmaz.
    assert (price.input_per_mtok, price.output_per_mtok) == (500_000_000, 3_000_000_000)
    assert (price.cache_read_per_mtok, price.unit) == (None, None)
    rows = connection.execute(select(model_image_options)).all()
    assert len(rows) == 6 * len(FAKE_IMAGE_MODELS)
    assert all(row.measured and row.expected_output_tokens for row in rows)
    rule = select(routing_rules).where(routing_rules.c.task_type == "image")
    assert connection.execute(rule).one().primary_model_id == FAKE_IMAGE_MODEL_ID


def test_litellmdeki_her_sahte_gorsel_modeli_kapali_ve_tablosuyla_eklenir(
    connection: Connection,
) -> None:
    """Hata modelleri panelden etkinleştirilip görsel kuralına seçilerek denenir. Etkinleştirme
    ölçülmüş boyut tablosu ister (#351), fiyatı ve tablosu açık modelinkiyle aynı."""
    seed(connection)

    config = yaml.safe_load(LITELLM_CONFIG.read_text(encoding="utf-8"))
    names = {
        m["model_name"] for m in config["model_list"] if m["model_name"].startswith("fake-image")
    }
    rows = connection.execute(
        select(
            models.c.code, models.c.status, models.c.deactivated_at, model_prices.c.output_per_mtok
        )
        .join(model_prices, model_prices.c.model_id == models.c.id)
        .where(models.c.kind == "image")
    ).all()
    assert {row.code for row in rows} == names
    for row in rows:
        assert row.status == ("active" if row.code == "fake-image" else "inactive")
        assert (row.deactivated_at is None) == (row.code == "fake-image")
        assert row.output_per_mtok == 3_000_000_000
    options = select(model_image_options.c.model_id, func.count()).group_by(
        model_image_options.c.model_id
    )
    assert {count for _, count in connection.execute(options)} == {6}


def test_default_ve_trial_kurallari_hizli_modeli_image_kurali_gorsel_modelini_gosterir(
    connection: Connection,
) -> None:
    seed(connection)

    model_id = connection.execute(
        select(models.c.id).where(models.c.code == "fake-chat")
    ).scalar_one()
    rules = connection.execute(select(routing_rules).order_by(routing_rules.c.task_type)).all()
    assert [(r.task_type, r.primary_model_id, r.fallback_model_id) for r in rules] == [
        ("default", model_id, None),
        ("image", FAKE_IMAGE_MODEL_ID, None),
        ("trial", model_id, None),
    ]


def test_modeller_litellmde_tanimli(connection: Connection) -> None:
    seed(connection)

    config = yaml.safe_load(LITELLM_CONFIG.read_text(encoding="utf-8"))
    defined = {item["model_name"] for item in config["model_list"]}
    seeded = connection.execute(select(models.c.gateway, models.c.gateway_model_name)).all()
    assert {gateway for gateway, _ in seeded} == {"litellm"}
    assert {name for _, name in seeded} <= defined


def test_tekrar_calisinca_elle_yapilan_degisiklik_kalir(connection: Connection) -> None:
    seed(connection)
    fake_id = FAKE_MODEL_ID
    real_id = uuid.uuid4()
    fake = connection.execute(select(models).where(models.c.id == fake_id)).one()._asdict()
    real = fake | {"id": real_id, "code": "gercek", "gateway_model_name": "gercek"}
    connection.execute(insert(models).values(real))
    connection.execute(update(routing_rules).values(primary_model_id=real_id))
    connection.execute(
        update(models)
        .where(models.c.id == fake_id)
        .values(status="inactive", deactivated_at=func.now())
    )

    seed(connection)

    counted = (models, model_prices, routing_rules, model_image_options)
    assert [_count(connection, table) for table in counted] == [16, 15, 3, 48]
    status = select(models.c.status).where(models.c.id == fake_id)
    assert connection.execute(status).scalar_one() == "inactive"
    primaries = connection.execute(select(routing_rules.c.primary_model_id)).scalars().all()
    assert primaries == [real_id] * 3
