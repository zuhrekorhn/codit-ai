"""Başlangıç verisi: boş bir katalogda sohbetin çalışması için gereken kayıtlar."""

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from sqlalchemy import Connection, Table, create_engine, func, insert, select, update

from model_service.adapters.tables import metadata, model_prices, models, routing_rules
from model_service.seed import FAKE_MODEL_ID, seed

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


def test_modeller_gecerli_fiyatiyla_eklenir(connection: Connection) -> None:
    seed(connection)

    rows = connection.execute(
        select(models, model_prices)
        .join(model_prices, model_prices.c.model_id == models.c.id)
        .where(model_prices.c.valid_from <= func.now())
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
    assert list(connection.execute(active).scalars()) == ["fake-chat", "fake-detailed"]


def test_default_ve_trial_kurallari_hizli_modeli_gosterir(connection: Connection) -> None:
    seed(connection)

    model_id = connection.execute(
        select(models.c.id).where(models.c.code == "fake-chat")
    ).scalar_one()
    rules = connection.execute(select(routing_rules).order_by(routing_rules.c.task_type)).all()
    assert [(r.task_type, r.primary_model_id, r.fallback_model_id) for r in rules] == [
        ("default", model_id, None),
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

    assert [_count(connection, t) for t in (models, model_prices, routing_rules)] == [8, 7, 2]
    status = select(models.c.status).where(models.c.id == fake_id)
    assert connection.execute(status).scalar_one() == "inactive"
    primaries = connection.execute(select(routing_rules.c.primary_model_id)).scalars().all()
    assert primaries == [real_id, real_id]
