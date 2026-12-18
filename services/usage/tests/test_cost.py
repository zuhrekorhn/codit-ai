"""Kaydın tutarının ayrılması ve eski olaylarda notun çıkarılması. Tutarlar USD mikro-cent.

OLD_RECORDS'taki örnekler migration'ın eski satırları dolduran SQL'ine de uygulanır. Böylece
aynı kuralın Python ve SQL hali birbirinden ayrılamaz.
"""

import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from usage_service.domain.cost import Cost, missing_notes, split_cost

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


@pytest.mark.parametrize(
    ("status", "is_trial", "estimated", "expected"),
    [
        # Olayda cost 1.000, platform_cost 200. Üyeden 1.000'in kredisi düşer.
        pytest.param("completed", False, False, Cost(1_200, 200, 200), id="uye"),
        pytest.param("completed", False, True, Cost(1_200, 200, 1_200), id="durdurulan"),
        pytest.param("completed", True, False, Cost(1_200, 1_200, 200), id="misafir"),
        pytest.param("failed", False, True, Cost(1_200, 1_200, 1_200), id="hata"),
    ],
)
def test_tutar_platformun_ve_tahminin_payina_ayrilir(
    status: Any, is_trial: bool, estimated: bool, expected: Cost
) -> None:
    cost = split_cost(1_000, 200, status=status, is_trial=is_trial, usage_estimated=estimated)

    assert cost == expected


DONE = {
    "status": "completed",
    "finish_reason": "stop",
    "input_tokens": 10,
    "output_tokens": 5,
    "usage_estimated": False,
    "reasoning_effort": "low",
    "has_fallback": False,
}
CUT = DONE | {"finish_reason": "cancelled", "usage_estimated": True}
FAILED = DONE | {"status": "failed", "finish_reason": None, "usage_estimated": True}
NO_TOKENS = {"input_tokens": None, "output_tokens": None}
UNKNOWN = ("cost_unknown",)
OLD_RECORDS = [
    pytest.param(DONE, (), id="biten_cevap"),
    pytest.param(CUT, ("counted_text", "cost_unknown"), id="durdurulan_dusunen_model"),
    pytest.param(
        CUT | {"reasoning_effort": None}, ("counted_text", "cost_unknown"), id="ayar_bilinmiyor"
    ),
    pytest.param(CUT | {"reasoning_effort": "none"}, ("counted_text",), id="dusunmeyen_model"),
    pytest.param(
        CUT | {"input_tokens": 0, "output_tokens": 0, "usage_estimated": False},
        UNKNOWN,
        id="metinden_once_durdurulan",
    ),
    pytest.param(FAILED | {"reasoning_effort": "none"}, ("counted_text",), id="yarida_hata"),
    pytest.param(FAILED | NO_TOKENS, UNKNOWN, id="tokensiz_hata"),
    pytest.param(
        FAILED | NO_TOKENS | {"usage_estimated": False}, UNKNOWN, id="tokensiz_hata_kesin_gorunen"
    ),
    pytest.param(
        DONE | {"has_fallback": True}, ("failed_attempt", "cost_unknown"), id="yedege_gecen"
    ),
]


@pytest.mark.parametrize(("record", "notes"), OLD_RECORDS)
def test_eski_olayin_notu_kaydin_kendisinden_cikar(
    record: dict[str, Any], notes: tuple[str, ...]
) -> None:
    assert missing_notes(**record) == notes


def test_migration_eski_kayitlari_ayni_kuralla_doldurur(
    monkeypatch: pytest.MonkeyPatch, empty_database_url: str
) -> None:
    """Dolu veritabanı: her örnek bir üye, bir misafir ve bir modelsiz hata olarak yazılır."""
    monkeypatch.setenv("USAGE_DATABASE_URL", empty_database_url)
    config = Config(toml_file=PYPROJECT)
    command.upgrade(config, "d5f20b8a6c13")
    engine = create_engine(empty_database_url)
    model, member = uuid.uuid4(), uuid.uuid4()
    expected: dict[uuid.UUID, tuple[int, int, list[str]]] = {}
    with engine.begin() as connection:
        for case in OLD_RECORDS:
            record, notes = case.values
            assert isinstance(record, dict)
            for workspace in (member, None):
                row_id = uuid.uuid4()
                failed = record["status"] == "failed"
                priced = record["input_tokens"] is not None
                cost = 700 if priced else 0
                # İstanbul'da 11 Aralık olan bir an. UTC günü alınsaydı özet satırı bulunmazdı.
                connection.execute(
                    OLD_ROW,
                    {
                        **{key: value for key, value in record.items() if key != "has_fallback"},
                        "id": row_id,
                        "workspace": workspace,
                        "trial": None if workspace else uuid.uuid4(),
                        "model": None if failed and not priced else model,
                        "error": "timeout" if failed else None,
                        "price": 1 if priced else None,
                        "cost": cost,
                        "fallback": uuid.uuid4() if record["has_fallback"] else None,
                        "at": datetime(2026, 12, 10, 22, 0, tzinfo=UTC),
                    },
                )
                parts = split_cost(
                    cost,
                    0,
                    status=record["status"],
                    is_trial=workspace is None,
                    usage_estimated=record["usage_estimated"],
                )
                expected[row_id] = (parts.platform, parts.estimated, list(notes))  # type: ignore[call-overload]
        connection.execute(OLD_DAYS)

    command.upgrade(config, "head")

    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT id, platform_cost, estimated_cost, cost_notes FROM tbl_usage_records")
        ).all()
        days = connection.execute(
            text(
                "SELECT usage_date, workspace_id IS NULL AS is_trial, sum(total_cost) AS total,"
                " sum(platform_cost) AS platform, sum(estimated_cost) AS estimated,"
                " sum(unknown_cost_count) AS unknown FROM tbl_usage_daily GROUP BY 1, 2 ORDER BY 2"
            )
        ).all()
    assert {row.id: (row[1], row[2], row[3]) for row in rows} == expected
    # 9 örneğin 7'si 700 tutar. Üyede yalnızca hata (1), misafirde hepsi platform gideridir.
    # Tahmini olanlar: durdurulan üç cevap ve yarıda hata. Altı örneğin tutarı eksik.
    day = date(2026, 12, 11)
    assert [tuple(row) for row in days] == [
        (day, False, 4_900, 700, 2_800, 6),
        (day, True, 4_900, 4_900, 2_800, 6),
    ]

    # Geri alınınca özet eski anlamına döner: yalnızca hata veren kayıtların maliyeti.
    command.downgrade(config, "d5f20b8a6c13")
    with engine.connect() as connection:
        lost = connection.execute(text("SELECT sum(lost_cost) FROM tbl_usage_daily")).scalar_one()
    engine.dispose()
    assert lost == 1_400


# Migration'dan önceki sütunlarla yazılır, bu yüzden tables.py kullanılmaz.
OLD_ROW = text(
    "INSERT INTO tbl_usage_records (id, source, ref_id, workspace_id, user_id, trial_session_id,"
    " model_id, status, error_code, input_tokens, output_tokens, input_per_mtok, output_per_mtok,"
    " cost, fallback_from_model_id, finish_reason, usage_estimated, reasoning_effort, occurred_at)"
    " VALUES (:id, 'chat', :id, :workspace, :workspace, :trial, :model, :status, :error,"
    " :input_tokens, :output_tokens, :price, :price, :cost, :fallback, :finish_reason,"
    " :usage_estimated, :reasoning_effort, :at)"
)
OLD_DAYS = text(
    "INSERT INTO tbl_usage_daily (id, usage_date, workspace_id, model_id, request_count,"
    " failed_count, input_tokens, output_tokens, unit_count, total_cost, lost_cost)"
    " SELECT gen_random_uuid(), DATE '2026-12-11', workspace_id, model_id, count(*),"
    " count(*) FILTER (WHERE status = 'failed'), 0, 0, 0, sum(cost), 0"
    " FROM tbl_usage_records GROUP BY workspace_id, model_id"
)
