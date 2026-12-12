"""Başlangıç verisi: boş bir katalogda sohbetin çalışması için gereken kayıtlar."""

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from sqlalchemy import Connection, Table, create_engine, func, insert, select, update

from model_service.adapters.tables import metadata, model_prices, models, routing_rules
from model_service.seed import seed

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


def test_aktif_model_gecerli_fiyatiyla_eklenir(connection: Connection) -> None:
    seed(connection)

    model = connection.execute(select(models)).one()
    assert (model.code, model.kind, model.status) == ("fake-chat", "text", "active")
    assert (model.context_window, model.max_output_tokens) == (128_000, 4_096)
    assert model.activated_at is not None

    started = select(model_prices).where(model_prices.c.valid_from <= func.now())
    price = connection.execute(started).one()
    assert price.model_id == model.id
    # 1 milyon token için giriş 3 $, çıkış 15 $.
    assert (price.input_per_mtok, price.output_per_mtok) == (300_000_000, 1_500_000_000)


def test_default_ve_trial_kurallari_modeli_gosterir(connection: Connection) -> None:
    seed(connection)

    model_id = connection.execute(select(models.c.id)).scalar_one()
    rules = connection.execute(select(routing_rules).order_by(routing_rules.c.task_type)).all()
    assert [(r.task_type, r.primary_model_id, r.fallback_model_id) for r in rules] == [
        ("default", model_id, None),
        ("trial", model_id, None),
    ]


def test_model_litellmde_tanimli(connection: Connection) -> None:
    seed(connection)

    config = yaml.safe_load(LITELLM_CONFIG.read_text(encoding="utf-8"))
    model = connection.execute(select(models)).one()
    assert model.gateway == "litellm"
    assert model.gateway_model_name in [item["model_name"] for item in config["model_list"]]


def test_tekrar_calisinca_elle_yapilan_degisiklik_kalir(connection: Connection) -> None:
    seed(connection)
    fake_id = connection.execute(select(models.c.id)).scalar_one()
    real_id = uuid.uuid4()
    fake = connection.execute(select(models)).one()._asdict()
    real = fake | {"id": real_id, "code": "gercek", "gateway_model_name": "gercek"}
    connection.execute(insert(models).values(real))
    connection.execute(update(routing_rules).values(primary_model_id=real_id))
    connection.execute(
        update(models)
        .where(models.c.id == fake_id)
        .values(status="inactive", deactivated_at=func.now())
    )

    seed(connection)

    assert [_count(connection, t) for t in (models, model_prices, routing_rules)] == [2, 1, 2]
    status = select(models.c.status).where(models.c.id == fake_id)
    assert connection.execute(status).scalar_one() == "inactive"
    primaries = connection.execute(select(routing_rules.c.primary_model_id)).scalars().all()
    assert primaries == [real_id, real_id]
