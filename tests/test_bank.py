from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.cli import load_fixture, read_fixture
from app.core import get_settings
from app.main import app
from app.models import Account, Client, ClientCounterparty, Counterparty, Document

DEMO = 2000000020
LOW_BALANCE_CLIENT = 2000000022
SHARED_ACCOUNT = "BY02BPSB30121962750139330010"


def headers(client_id: int = DEMO, *, expired: bool = False) -> dict[str, str]:
    expiry = datetime.now(UTC) + timedelta(hours=-1 if expired else 1)
    token = jwt.encode(
        {"sub": str(client_id), "exp": expiry},
        get_settings().bank_jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}", "X-Request-ID": str(uuid4())}


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    if not get_settings().postgres_db.endswith("_test"):
        pytest.fail("Set POSTGRES_DB to a dedicated migrated database ending in _test.")
    await load_fixture("reset", read_fixture())
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://test") as http,
    ):
        yield http


async def test_profile_and_counterparty_filters(client: AsyncClient) -> None:
    response = await client.get(f"/api/v1/clients/{DEMO}", headers=headers())
    assert response.status_code == 200
    assert response.json()["id"] == DEMO
    assert response.json()["accounts"][0] == SHARED_ACCOUNT

    url = f"/api/v1/clients/{DEMO}/counterparties"
    by_name = await client.get(url, params={"name": "аЛьФа"}, headers=headers())
    assert by_name.status_code == 200
    assert len(by_name.json()) == 1
    match = by_name.json()[0]
    by_unp = await client.get(url, params={"unp": match["unp"]}, headers=headers())
    assert by_unp.json() == [match]
    empty = await client.get(url, params={"name": "Без совпадений"}, headers=headers())
    assert empty.json() == []


async def test_document_filters_and_pagination(client: AsyncClient) -> None:
    url = f"/api/v1/clients/{DEMO}/documents"
    params = {"statusId": "17041", "docType": "PAYDOCBY"}
    result = await client.get(url, params=params, headers=headers())
    assert result.status_code == 200
    all_docs = result.json()
    assert len(all_docs) == 6

    page = await client.get(
        url, params={**params, "limit": "2", "offset": "1"}, headers=headers()
    )
    assert page.json() == all_docs[1:3]
    result = await client.get(
        url,
        params={**params, "dateFrom": "2026-11-12", "dateTo": "2026-11-12"},
        headers=headers(),
    )
    latest = result.json()[0]
    assert latest["id"] == 20095193
    assert latest["status"]["name"] == "Исполнен"
    attrs = {item["enumName"]: item["value"] for item in latest["attributes"]}
    assert attrs["COMMON_COLUMNS_AMOUNT"] == "840.50"
    assert attrs["COMMON_COLUMNS_DATE_EXECUTION"].startswith("12.11.2026")
    assert "Альфа" in attrs["COMMON_COLUMNS_CONTRAGENT"]
    for favorite in ("true", "false"):
        filtered = await client.get(
            url, params={"isFavorite": favorite}, headers=headers()
        )
        assert filtered.json() == [
            d for d in all_docs if d["isFavorite"] == (favorite == "true")
        ]
    empty = await client.get(url, params={"statusId": "1"}, headers=headers())
    assert empty.json() == []


async def test_counterparty_directory_preserves_multiple_accounts(
    client: AsyncClient,
) -> None:
    owner = 2000000030
    response = await client.get(
        f"/api/v1/clients/{owner}/counterparties",
        params={"unp": "200000107"},
        headers=headers(owner),
    )
    assert response.status_code == 200
    entries = response.json()
    assert [entry["counterparty_id"] for entry in entries] == ["CP-007", "CP-007"]
    assert len({entry["account"] for entry in entries}) == 2


async def test_balances_are_scoped_to_the_owner(client: AsyncClient) -> None:
    url = f"/api/v1/accounts/{SHARED_ACCOUNT}/balance"
    first = await client.get(url, headers=headers(DEMO))
    other = await client.get(url, headers=headers(2000000030))
    assert first.json()["balance"] == "24950.00"
    assert other.json()["clientId"] == 2000000030
    assert other.json()["balance"] != first.json()["balance"]
    assert first.json()["currency"] == {"code": "933", "alphaCode": "BYN"}
    assert (
        await client.get(url, headers=headers(LOW_BALANCE_CLIENT))
    ).status_code == 403

    profile = await client.get(
        f"/api/v1/clients/{LOW_BALANCE_CLIENT}", headers=headers(LOW_BALANCE_CLIENT)
    )
    accounts = profile.json()["accounts"]
    assert len(accounts) == 2
    replies = [
        await client.get(
            f"/api/v1/accounts/{iban}/balance", headers=headers(LOW_BALANCE_CLIENT)
        )
        for iban in accounts
    ]
    available, unavailable = sorted(replies, key=lambda reply: reply.status_code)
    assert available.json()["balance"] == "18.00"
    assert unavailable.status_code == 404
    assert unavailable.json()["error"]["code"] == "ACCOUNT_BALANCE_UNAVAILABLE"


async def test_authentication_and_invalid_input(client: AsyncClient) -> None:
    base = f"/api/v1/clients/{DEMO}"
    assert (
        await client.get(base, headers={"X-Request-ID": str(uuid4())})
    ).status_code == 401
    assert (await client.get(base, headers=headers(expired=True))).status_code == 401
    assert (
        await client.get(base, headers=headers(LOW_BALANCE_CLIENT))
    ).status_code == 403
    assert (
        await client.get(base, headers={"Authorization": headers()["Authorization"]})
    ).status_code == 400
    assert (
        await client.get(f"{base}/documents?limit=101", headers=headers())
    ).status_code == 400
    invalid_dates = await client.get(
        f"{base}/documents?dateFrom=2026-12-02&dateTo=2026-12-01",
        headers=headers(),
    )
    assert invalid_dates.status_code == 400
    assert (
        await client.get("/api/v1/accounts/not-an-iban/balance", headers=headers())
    ).status_code == 400


async def test_reset_restores_fixture_and_seed_preserves_state(
    client: AsyncClient,
) -> None:
    engine = create_async_engine(get_settings().database_url)
    try:
        sessions = async_sessionmaker(engine)
        async with sessions.begin() as session:
            for model, expected in (
                (Client, 10),
                (Counterparty, 15),
                (ClientCounterparty, 15),
                (Document, 30),
            ):
                assert (
                    await session.scalar(select(func.count()).select_from(model))
                    == expected
                )
            assert await session.scalar(select(func.count(Account.balance))) == 15
            await session.execute(
                update(Account)
                .where(Account.client_id == DEMO, Account.iban == SHARED_ACCOUNT)
                .values(balance=Decimal("1.00"))
            )
        url = f"/api/v1/accounts/{SHARED_ACCOUNT}/balance"
        fixture = read_fixture()
        await load_fixture("seed", fixture)
        assert (await client.get(url, headers=headers())).json()["balance"] == "1.00"
        await load_fixture("reset", fixture)
        assert (await client.get(url, headers=headers())).json()[
            "balance"
        ] == "24950.00"
    finally:
        await engine.dispose()
