"""Yöneticinin şikâyet uçları: HTTP'den gerçek PostgreSQL'e kadar."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from chat_contract import assert_matches
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from one_turn_chat import CONVERSATION, FIRST, MODEL, SECOND, WORKSPACE, Chat
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.message_reports import SqlMessageReports
from chat_service.adapters.tables import audit_logs, message_reports
from chat_service.config import ChatApiSettings
from chat_service.domain.report import Report, ReportNotFoundError, Reviewer
from chat_service.main import create_app

pytestmark = pytest.mark.anyio
REPORTS = "/v1/admin/chat/reports"
COUNTS = "/v1/admin/chat/report-counts"
AUDIT_LOGS = "/v1/admin/chat/audit-logs"
ADMIN = User(uuid.uuid4(), frozenset(), frozenset({"admin", "user"}), second_factor=True)


@pytest.fixture
def app(settings: ChatApiSettings) -> FastAPI:
    app = create_app(settings)
    app.dependency_overrides[current_user] = lambda: ADMIN
    return app


@pytest.fixture
async def client(app: FastAPI, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        yield client


@pytest.fixture
async def reports(engine: AsyncEngine, cipher: DataKeyCipher) -> SqlMessageReports:
    """Aynı sorunun iki cevabı da şikâyet edildi, ikisi de aynı anda."""
    chat = Chat(engine, cipher)
    await chat.start()
    await chat.finish(FIRST, text="Gizli cevap")
    await chat.regenerate()
    reports = SqlMessageReports(engine, cipher)
    await reports.add(FIRST, Report("harmful", "Tehlikeli öneri"))
    await reports.add(SECOND, Report("refused", None))
    async with engine.begin() as connection:
        same_time = datetime(2026, 12, 1, 9, tzinfo=UTC)
        await connection.execute(update(message_reports).values(created_at=same_time))
    return reports


async def _items(client: AsyncClient, **params: Any) -> list[dict[str, Any]]:
    response = await client.get(REPORTS, params=params)
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


async def _audit_count(engine: AsyncEngine) -> int:
    async with engine.connect() as connection:
        query = select(func.count()).select_from(audit_logs)
        return int((await connection.execute(query)).scalar_one())


async def test_yonetici_sikayeti_gorur_ama_cevabi_gormez(
    client: AsyncClient, reports: SqlMessageReports
) -> None:
    response = await client.get(REPORTS)

    by_id = {item["message_id"]: item for item in response.json()["items"]}
    assert by_id[str(FIRST)] == {
        "message_id": str(FIRST),
        "workspace_id": str(WORKSPACE),
        "model_id": str(MODEL),
        "kind": "text",
        "reason": "harmful",
        "note": "Tehlikeli öneri",
        "is_note_unreadable": False,
        "created_at": "2026-12-01T09:00:00Z",
        "reviewed_at": None,
    }
    assert (by_id[str(SECOND)]["note"], by_id[str(SECOND)]["is_note_unreadable"]) == (None, False)
    assert "Gizli cevap" not in response.text
    for item in by_id.values():
        assert_matches("AdminReport", item)


async def test_ayni_anda_gelen_sikayetler_sayfalarda_atlanmaz(
    client: AsyncClient, reports: SqlMessageReports
) -> None:
    first = (await client.get(REPORTS, params={"limit": 1})).json()
    second = (await client.get(REPORTS, params={"limit": 1, "cursor": first["next_cursor"]})).json()

    seen = [item["message_id"] for item in first["items"] + second["items"]]
    assert sorted(seen) == sorted([str(FIRST), str(SECOND)])
    assert second["next_cursor"] is None


async def test_en_yeni_sikayet_ustte(
    client: AsyncClient, reports: SqlMessageReports, engine: AsyncEngine
) -> None:
    for newest in (FIRST, SECOND):
        async with engine.begin() as connection:
            await connection.execute(
                update(message_reports)
                .where(message_reports.c.message_id == newest)
                .values(created_at=func.now())
            )
        assert (await _items(client))[0]["message_id"] == str(newest)


async def test_acilamayan_not_listeyi_bozmaz(
    client: AsyncClient,
    reports: SqlMessageReports,
    engine: AsyncEngine,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(message_reports)
            .where(message_reports.c.message_id == FIRST)
            .values(note_encrypted=b"bozuk")
        )

    by_id = {item["message_id"]: item for item in await _items(client)}

    assert len(by_id) == 2
    assert (by_id[str(FIRST)]["note"], by_id[str(FIRST)]["is_note_unreadable"]) == (None, True)
    [record] = [one for one in caplog.records if one.message == "report.note_unreadable"]
    assert record.__dict__["message_id"] == str(FIRST)


async def test_bakilan_sikayet_ayrilir_ve_kaydedilir(
    client: AsyncClient, reports: SqlMessageReports
) -> None:
    # İkinci basış bir şey değiştirmez.
    for _ in range(2):
        assert (await client.put(f"{REPORTS}/{FIRST}/review")).status_code == 204

    [reviewed] = await _items(client, is_reviewed=True)
    [waiting] = await _items(client, is_reviewed=False)
    assert (reviewed["message_id"], waiting["message_id"]) == (str(FIRST), str(SECOND))
    assert reviewed["reviewed_at"] is not None
    response = await client.get(AUDIT_LOGS, params={"topic": "reports"})
    [log] = response.json()["items"]
    assert log["actor_user_id"] == str(ADMIN.user_id)
    assert log["actor_roles"] == ["admin", "user"]
    assert (log["action"], log["target_type"], log["target_id"]) == (
        "report.reviewed",
        "report",
        str(FIRST),
    )
    # Kullanıcının notu denetim kaydına girmez, o kayıt silinemez.
    assert "Tehlikeli" not in response.text


async def test_iki_yonetici_ayni_anda_bakarsa_tek_kayit_yazilir(
    client: AsyncClient, reports: SqlMessageReports, engine: AsyncEngine
) -> None:
    responses = await asyncio.gather(*(client.put(f"{REPORTS}/{FIRST}/review") for _ in range(5)))

    assert {response.status_code for response in responses} == {204}
    assert await _audit_count(engine) == 1


async def test_kayit_yazilamazsa_isaret_de_geri_alinir(
    client: AsyncClient, reports: SqlMessageReports, engine: AsyncEngine
) -> None:
    def fail(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "INSERT INTO tbl_audit_logs" in statement:
            raise RuntimeError("yazılamadı")

    event.listen(engine.sync_engine, "before_cursor_execute", fail)
    try:
        with pytest.raises(RuntimeError):
            await reports.review(Reviewer(ADMIN.user_id, ADMIN.roles), FIRST)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", fail)

    assert len(await _items(client, is_reviewed=False)) == 2


async def test_olmayan_sikayete_bakilamaz(
    client: AsyncClient, reports: SqlMessageReports, engine: AsyncEngine
) -> None:
    missing = uuid.uuid4()

    response = await client.put(f"{REPORTS}/{missing}/review")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert await _audit_count(engine) == 0
    with pytest.raises(ReportNotFoundError):
        await reports.review(Reviewer(ADMIN.user_id, ADMIN.roles), missing)


async def test_model_ve_nedene_gore_sayilar(
    client: AsyncClient, reports: SqlMessageReports, engine: AsyncEngine
) -> None:
    model = str(MODEL)
    counts = (await client.get(COUNTS)).json()["items"]
    assert counts == [
        {"model_id": model, "reason": "harmful", "count": 1},
        {"model_id": model, "reason": "refused", "count": 1},
    ]
    assert_matches("ReportCount", counts[0])

    async with engine.begin() as connection:
        await connection.execute(update(message_reports).values(reason="harmful"))
    assert (await client.get(COUNTS)).json()["items"] == [
        {"model_id": model, "reason": "harmful", "count": 2}
    ]


async def test_silinen_sohbetin_sikayeti_kalici_silinene_kadar_kalir(
    app: FastAPI, client: AsyncClient, reports: SqlMessageReports
) -> None:
    member = User(uuid.uuid4(), frozenset({WORKSPACE}), frozenset())
    app.dependency_overrides[current_user] = lambda: member
    path = f"/v1/workspaces/{WORKSPACE}/conversations/{CONVERSATION}"
    assert (await client.delete(path)).status_code == 204
    app.dependency_overrides[current_user] = lambda: ADMIN

    assert len(await _items(client)) == 2


async def test_bozuk_imlec_dogrulama_hatasidir(client: AsyncClient) -> None:
    assert (await client.get(REPORTS, params={"cursor": "bozuk"})).status_code == 422


@pytest.mark.parametrize("role", ["user", "moderator"])
async def test_yonetici_olmayan_gorup_isaretleyemez(
    app: FastAPI, client: AsyncClient, reports: SqlMessageReports, role: str
) -> None:
    other = User(uuid.uuid4(), frozenset({WORKSPACE}), frozenset({role}))
    app.dependency_overrides[current_user] = lambda: other

    for path in (REPORTS, COUNTS, AUDIT_LOGS):
        assert (await client.get(path)).status_code == 403, path
    assert (await client.put(f"{REPORTS}/{FIRST}/review")).status_code == 403
