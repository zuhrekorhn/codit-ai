"""Günlük sınırlar: rezerv ucu, gerçek uygulama ve PostgreSQL ile."""

import asyncio
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx2 import AsyncClient, Response
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    daily_spending,
    spending_limits,
    spendings,
)
from billing_service.domain.daily_spending import Usage, seconds_to_next_day

pytestmark = pytest.mark.anyio

URL = "/internal/reservations"
WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")


async def _limit(engine: AsyncEngine, total: int, free: int, workspace: int) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(spending_limits).values(
                total_limit_cost=total, free_limit_cost=free, free_workspace_limit_cost=workspace
            )
        )


async def _give_paid(engine: AsyncEngine, cost: int, workspace_id: uuid.UUID = WORKSPACE) -> None:
    """Bu maliyeti karşılayan ücretli kredi verir."""
    async with engine.begin() as connection:
        await connection.execute(
            insert(credit_grants).values(
                workspace_id=workspace_id,
                source="adjustment",
                amount_millicredits=cost // 100,
            )
        )


async def _member(
    chat: AsyncClient, cost: int, workspace_id: uuid.UUID | None = WORKSPACE, **changes: Any
) -> Response:
    body = {
        "source": "chat",
        "ref_id": str(uuid.uuid4()),
        "workspace_id": workspace_id and str(workspace_id),
        "trial_session_id": None,
        "kind": None,
        "estimated_cost": cost,
        "max_duration_seconds": 300,
    }
    return await chat.post(URL, json=body | changes)


async def _guest(chat: AsyncClient, cost: int) -> Response:
    return await _member(chat, cost, workspace_id=None, trial_session_id=str(uuid.uuid4()))


async def _spend(engine: AsyncEngine, cost: int, *, is_free: bool = True) -> None:
    """Açık işlerin hepsi bu tutarla bitmiş gibi yazar."""
    async with engine.begin() as connection:
        await connection.execute(
            update(spendings).values(status="reported", reported_cost=cost, counted_cost=cost)
        )
        await connection.execute(
            update(daily_spending).values(
                total_spent_cost=cost,
                total_reserved_cost=0,
                free_spent_cost=cost if is_free else 0,
                free_reserved_cost=0,
            )
        )
        await connection.execute(
            update(credit_reservations).values(status="cancelled", closed_at=func.now())
        )


def _problem(response: Response) -> tuple[int, str, int | None]:
    body = response.json()
    return response.status_code, body["code"], body["available_cost"]


async def test_200_istek_ayni_anda_gelince_sinir_asilmaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 5_000, 2_000, 1_000)
    workspaces = [uuid.uuid4() for _ in range(100)]
    for workspace_id in workspaces:
        await _give_paid(engine, 100, workspace_id)

    answers = await asyncio.gather(
        *(_member(chat, 100, workspace_id) for workspace_id in workspaces),
        *(_guest(chat, 100) for _ in range(100)),
    )

    async with engine.connect() as connection:
        day = (await connection.execute(select(daily_spending))).one()
        jobs = await connection.scalar(select(func.count()).select_from(spendings))
    assert Counter(answer.status_code for answer in answers) == {200: 50, 429: 150}
    assert day.total_reserved_cost == 5_000
    assert day.free_reserved_cost <= 2_000
    # Reddedilen istek iz bırakmaz.
    assert jobs == 50


async def test_gunun_ilk_istekleri_ayni_anda_gelince_sinir_kadari_gecer(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 300, 300, 0)

    # İlki sınırdan büyük, reddedilir. Günün satırını onun açmış olması diğerlerini bozmaz.
    answers = await asyncio.gather(_guest(chat, 400), *(_guest(chat, 100) for _ in range(10)))

    assert Counter(answer.status_code for answer in answers) == {200: 3, 429: 8}


async def test_genel_sinir_doluysa_ucretli_mesaj_da_gecmez(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _give_paid(engine, 100_000)
    assert (await _member(chat, 100)).status_code == 200
    await _limit(engine, 1_000, 500, 500)
    await _spend(engine, 1_000, is_free=False)

    refused = await _member(chat, 100)

    assert _problem(refused) == (429, "daily_spending_limit_reached", None)
    midnight = seconds_to_next_day(datetime.now(UTC))
    assert abs(int(refused.headers["retry-after"]) - midnight) < 5


async def test_yer_yalnizca_suren_cevaplar_yuzunden_yoksa_beklemesi_soylenir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 1_000, 1_000, 0)
    assert (await _guest(chat, 950)).status_code == 200

    refused = await _guest(chat, 100)

    assert _problem(refused) == (429, "spending_capacity_busy", None)
    assert refused.headers["retry-after"] == "30"


async def test_ucretsiz_sinir_doluysa_misafir_gecmez_ucretli_uye_gecer(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _give_paid(engine, 100_000)
    assert (await _guest(chat, 100)).status_code == 200
    await _limit(engine, 10_000, 1_000, 1_000)
    await _spend(engine, 1_000)

    assert _problem(await _guest(chat, 100)) == (429, "free_daily_limit_reached", None)
    assert (await _member(chat, 100)).status_code == 200


async def test_ucretsiz_sinira_takilan_uye_ucretli_kredisi_kadar_isteyebilir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _give_paid(engine, 5_000)
    assert (await _guest(chat, 100)).status_code == 200
    await _limit(engine, 100_000, 10_000, 10_000)
    await _spend(engine, 10_000)

    refused = await _member(chat, 6_000)

    assert _problem(refused) == (429, "free_daily_limit_reached", 5_000)
    assert (await _member(chat, 5_000)).status_code == 200


async def test_alanin_ucretsiz_siniri_harcanan_tutarla_dolar(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 100_000, 100_000, 1_000)
    assert (await _member(chat, 900)).status_code == 200
    # Yeni tahmin hesaba katılmaz, 900'lük ikinci istek de geçer.
    assert (await _member(chat, 900)).status_code == 200
    assert _problem(await _member(chat, 1)) == (429, "spending_capacity_busy", 0)
    # Başka bir alan etkilenmez.
    assert (await _member(chat, 900, uuid.uuid4())).status_code == 200

    await _spend(engine, 1_000)

    refused = await _member(chat, 1)
    assert _problem(refused) == (429, "free_workspace_limit_reached", 0)


async def test_alanin_dunku_kullanimi_bugunu_etkilemez(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 100_000, 100_000, 1_000)
    assert (await _member(chat, 900)).status_code == 200
    async with engine.begin() as connection:
        await connection.execute(
            update(spendings).values(
                day=spendings.c.day - 1, status="reported", reported_cost=5_000
            )
        )

    assert (await _member(chat, 900)).status_code == 200


async def test_sonucu_gelmeyen_isin_tahmini_alani_gun_sonuna_kadar_durdurmaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 100_000, 100_000, 1_000)
    assert (await _member(chat, 1_000)).status_code == 200
    async with engine.begin() as connection:
        await connection.execute(
            update(spendings).values(expires_at=func.now() - timedelta(seconds=1))
        )

    assert (await _member(chat, 1_000)).status_code == 200


async def test_tek_ucretsiz_cevap_alanin_sinirindan_fazla_yer_ayiramaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 100_000, 100_000, 1_000)

    refused = await _member(chat, 1_001)

    # Kullanıcının kredisi yetiyor. Daha kısa bir cevap istenirse geçer.
    assert _problem(refused) == (429, "free_message_too_expensive", 1_000)
    assert "retry-after" not in refused.headers
    assert (await _member(chat, 1_000)).status_code == 200


async def test_kredi_de_yetmiyorsa_tek_cevabin_siniri_kadari_onerilir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 10**9, 10**9, 1_000)

    refused = await _member(chat, 60_000_000)

    assert _problem(refused) == (402, "insufficient_credit", 1_000)
    assert (await _member(chat, 1_000)).status_code == 200


async def test_misafire_alanin_siniri_uygulanmaz(chat: AsyncClient, engine: AsyncEngine) -> None:
    await _limit(engine, 100_000, 100_000, 1_000)

    assert (await _guest(chat, 1_001)).status_code == 200


async def test_beklemekle_acilmayacak_sinir_once_soylenir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _give_paid(engine, 100_000)
    assert (await _member(chat, 100)).status_code == 200
    await _limit(engine, 1_000, 500, 500)
    await _spend(engine, 950, is_free=False)
    assert (await _guest(chat, 40)).status_code == 200
    async with engine.begin() as connection:
        await connection.execute(update(daily_spending).values(free_reserved_cost=450))

    # Ücretsiz sınır yalnızca süren cevaplar yüzünden dolu, genel sınır ise harcanmış.
    assert _problem(await _guest(chat, 60)) == (429, "daily_spending_limit_reached", None)


async def test_sinir_sifirsa_bedava_model_de_calismaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 0, 0, 0)

    assert _problem(await _guest(chat, 0)) == (429, "free_daily_limit_reached", None)
    assert _problem(await _member(chat, 0)) == (429, "daily_spending_limit_reached", None)


async def test_reddedilen_uyenin_yalnizca_hos_geldin_kredisi_kalir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 0, 0, 0)

    assert (await _member(chat, 100)).status_code == 429

    async with engine.connect() as connection:
        assert (await connection.execute(select(credit_grants.c.source))).all() == [("trial",)]
        for table in (credit_reservations, spendings, daily_spending):
            assert (await connection.execute(select(table))).all() == []


async def test_tekrar_gelen_istek_sinir_dolsa_da_ilk_cevabini_alir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    ref_id = str(uuid.uuid4())
    first = await _member(chat, 100, ref_id=ref_id)
    await _limit(engine, 0, 0, 0)

    again = await _member(chat, 100, ref_id=ref_id)

    assert (again.status_code, again.json()) == (200, first.json())


def test_gece_yarisina_kalan_sure_istanbul_saatiyle_hesaplanir() -> None:
    # İstanbul'da saat 23.59.30.
    assert seconds_to_next_day(datetime(2026, 12, 20, 20, 59, 30, tzinfo=UTC)) == 30
    # Tam gece yarısında yeni günün tamamı kalmıştır.
    assert seconds_to_next_day(datetime(2026, 12, 20, 21, 0, tzinfo=UTC)) == 24 * 60 * 60


def test_kullanim_yeni_istekle_birlikte_siniri_asiyorsa_doludur() -> None:
    assert not Usage(spent=90, reserved=500).is_full(100, needed=10)
    assert Usage(spent=90, reserved=0).is_full(100, needed=11)


async def _per_workspace(engine: AsyncEngine, **values: int) -> None:
    async with engine.begin() as connection:
        await connection.execute(update(spending_limits).values(values))


async def test_ayni_anda_gelen_isteklerden_yalnizca_sinir_kadari_gecer(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _per_workspace(engine, max_open_answers=3)
    other = uuid.uuid4()

    answers = await asyncio.gather(
        *(_member(chat, 100) for _ in range(10)), _member(chat, 100, other)
    )

    assert Counter(answer.status_code for answer in answers[:10]) == {200: 3, 429: 7}
    # Bir üyenin cevapları başkasını bekletmez.
    assert answers[10].status_code == 200
    refused = next(answer for answer in answers if answer.status_code == 429)
    assert _problem(refused) == (429, "too_many_open_answers", None)
    assert refused.headers["Retry-After"] == "30"


async def test_biten_ve_suresi_dolan_is_yeni_cevabi_engellemez(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _per_workspace(engine, max_open_answers=1)
    assert (await _member(chat, 100)).status_code == 200
    assert (await _member(chat, 100)).status_code == 429

    async with engine.begin() as connection:
        now = datetime.now(UTC)
        await connection.execute(update(spendings).values(expires_at=now - timedelta(seconds=1)))
    assert (await _member(chat, 100)).status_code == 200

    await _spend(engine, 100)
    assert (await _member(chat, 100)).status_code == 200


async def test_dun_baslayan_cevap_suruyorsa_sayilir(chat: AsyncClient, engine: AsyncEngine) -> None:
    await _per_workspace(engine, max_open_answers=1)
    await _member(chat, 100)
    async with engine.begin() as connection:
        await connection.execute(update(spendings).values(day=spendings.c.day - 1))

    assert _problem(await _member(chat, 100))[1] == "too_many_open_answers"


async def test_uye_genel_sinirdan_yalnizca_payini_harcar(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 4_000, 2_000, 1_000)
    await _per_workspace(engine, workspace_share_percent=25)
    await _give_paid(engine, 100_000)
    await _member(chat, 100)
    await _spend(engine, 700, is_free=False)

    refused = await _member(chat, 400)

    # Payı 1.000, kalan 300. Daha kısa bir cevap geçer.
    assert _problem(refused) == (429, "workspace_share_reached", 300)
    assert int(refused.headers["Retry-After"]) == pytest.approx(
        seconds_to_next_day(datetime.now(UTC)), abs=60
    )
    assert (await _member(chat, 300)).status_code == 200
    other = uuid.uuid4()
    await _give_paid(engine, 100_000, other)
    assert (await _member(chat, 400, other)).status_code == 200


async def test_paydan_buyuk_cevap_yarin_da_gecmez(chat: AsyncClient, engine: AsyncEngine) -> None:
    await _limit(engine, 4_000, 2_000, 1_000)
    await _per_workspace(engine, workspace_share_percent=25)
    await _give_paid(engine, 100_000)

    refused = await _member(chat, 1_001)

    assert _problem(refused) == (429, "answer_over_workspace_share", 1_000)
    assert "Retry-After" not in refused.headers


async def test_pay_suren_cevaplarla_doluysa_beklemesi_soylenir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 4_000, 2_000, 1_000)
    await _per_workspace(engine, workspace_share_percent=25)
    await _give_paid(engine, 100_000)
    await _member(chat, 800)

    refused = await _member(chat, 300)

    assert _problem(refused) == (429, "spending_capacity_busy", 200)
    assert refused.headers["Retry-After"] == "30"


async def test_kredi_yetmeyince_onerilen_tutar_payi_asmaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 4_000, 2_000, 1_000)
    await _per_workspace(engine, workspace_share_percent=10)

    assert _problem(await _member(chat, 50_000_001)) == (402, "insufficient_credit", 400)


async def test_site_durdurulduysa_uyeye_pay_degil_sitenin_siniri_soylenir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 0, 0, 0)
    await _per_workspace(engine, workspace_share_percent=25)
    await _give_paid(engine, 100_000)

    assert _problem(await _member(chat, 100))[1] == "daily_spending_limit_reached"


async def test_pay_yuzde_yuzse_uye_sinirin_hepsini_kullanabilir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _limit(engine, 4_000, 2_000, 1_000)
    await _give_paid(engine, 100_000)

    assert (await _member(chat, 4_000)).status_code == 200
