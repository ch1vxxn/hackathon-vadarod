from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from app import services
from app.cli import load_fixture, read_fixture
from app.core import get_settings
from app.main import app
from app.models import Account, Client, ClientCounterparty, Counterparty, Document
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

DEMO = 2000000020
LOW_BALANCE_CLIENT = 2000000022
SHARED_ACCOUNT = "BY02BPSB30121962750139330010"
PRIMARY_ONLY_ACCOUNT = "BY03BPSB30121692710539330020"
LOW_BALANCE_ACCOUNT = "BY02BPSB30121962750139330011"
UNKNOWN_BALANCE_ACCOUNT = "BY66BPSB30121962750139330012"


async def test_recent_operations_are_scoped_filtered_and_capped(
    client: AsyncClient,
    headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2030, 1, 3, 10, tzinfo=UTC)
    cutoff = now - timedelta(hours=48)

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(services, "datetime", FrozenClock)
    payload = read_fixture().documents[0].document.model_dump()

    def operation(
        id: int, executed_at: datetime | None, *, status: int = 17041, owner: int = DEMO
    ) -> Document:
        return Document(
            id=id,
            client_id=owner,
            doc_type="PAYDOCBY",
            status_id=status,
            is_favorite=False,
            doc_date=now.date() - timedelta(days=10),
            executed_at=executed_at,
            amount=Decimal("10.50"),
            payload=payload,
        )

    async with app.state.bank_sessions.begin() as session:
        session.add_all(
            [
                operation(1, cutoff),
                operation(2, cutoff - timedelta(microseconds=1)),
                operation(3, now + timedelta(microseconds=1)),
                operation(4, now, status=17042),
                operation(5, now, owner=LOW_BALANCE_CLIENT),
                operation(6, None, status=17020),
            ]
        )
    path = "/bubi/v1/operations"
    assert (await client.get(path)).status_code == 401
    result = await client.get(path, headers=headers())
    assert result.status_code == 200
    assert [item["documentId"] for item in result.json()] == [1]
    assert result.json()[0]["amount"] == "10.50"
    other = await client.get(path, headers=headers(LOW_BALANCE_CLIENT))
    assert [item["documentId"] for item in other.json()] == [5]

    async with app.state.bank_sessions.begin() as session:
        session.add_all([operation(id, now) for id in range(10, 32)])
    result = await client.get(path, headers=headers())
    assert [item["documentId"] for item in result.json()] == list(range(31, 11, -1))


async def test_profile_and_counterparty_filters(
    client: AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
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


async def test_document_filters_and_pagination(
    client: AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    url = f"/api/v1/clients/{DEMO}/documents"
    params = {"statusId": "17041", "docType": "PAYDOCBY"}
    result = await client.get(url, params=params, headers=headers())
    assert result.status_code == 200
    all_docs = result.json()
    assert len(all_docs) == 15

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
            url, params={**params, "isFavorite": favorite}, headers=headers()
        )
        assert filtered.json() == [
            d for d in all_docs if d["isFavorite"] == (favorite == "true")
        ]
    empty = await client.get(url, params={"statusId": "1"}, headers=headers())
    assert empty.json() == []

    first_page = await client.get(url, headers=headers())
    second_page = await client.get(url, params={"offset": "20"}, headers=headers())
    assert len(first_page.json()) == 20
    assert len(second_page.json()) == 4
    ids = {doc["id"] for doc in [*first_page.json(), *second_page.json()]}
    assert len(ids) == 24
    for status in (17000, 17020, 17042):
        result = await client.get(url, params={"statusId": status}, headers=headers())
        assert len(result.json()) == 3
        for doc in result.json():
            assert doc["status"]["id"] == status
            attributes = {item["enumName"]: item["value"] for item in doc["attributes"]}
            assert attributes["COMMON_COLUMNS_DATE_EXECUTION"] is None


async def test_counterparty_directory_preserves_multiple_accounts(
    client: AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    owner = LOW_BALANCE_CLIENT
    response = await client.get(
        f"/api/v1/clients/{owner}/counterparties",
        params={"unp": "200000107"},
        headers=headers(owner),
    )
    assert response.status_code == 200
    entries = response.json()
    assert [entry["counterparty_id"] for entry in entries] == ["CP-007", "CP-007"]
    assert len({entry["account"] for entry in entries}) == 2
    unrelated = await client.get(
        f"/api/v1/clients/{DEMO}/counterparties",
        params={"unp": "200000107"},
        headers=headers(),
    )
    assert unrelated.json() == []


async def test_balances_are_scoped_to_the_owner(
    client: AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    url = f"/api/v1/accounts/{SHARED_ACCOUNT}/balance"
    first = await client.get(url, headers=headers(DEMO))
    other = await client.get(url, headers=headers(LOW_BALANCE_CLIENT))
    assert first.json()["balance"] == "24950.00"
    assert other.json()["clientId"] == LOW_BALANCE_CLIENT
    assert other.json()["balance"] == "342.60"
    assert first.json()["currency"] == {"code": "933", "alphaCode": "BYN"}
    assert (
        await client.get(
            f"/api/v1/accounts/{PRIMARY_ONLY_ACCOUNT}/balance",
            headers=headers(LOW_BALANCE_CLIENT),
        )
    ).status_code == 403

    profile = await client.get(
        f"/api/v1/clients/{LOW_BALANCE_CLIENT}", headers=headers(LOW_BALANCE_CLIENT)
    )
    accounts = profile.json()["accounts"]
    assert len(accounts) == 11
    assert accounts[:2] == [UNKNOWN_BALANCE_ACCOUNT, LOW_BALANCE_ACCOUNT]
    available = await client.get(
        f"/api/v1/accounts/{LOW_BALANCE_ACCOUNT}/balance",
        headers=headers(LOW_BALANCE_CLIENT),
    )
    unavailable = await client.get(
        f"/api/v1/accounts/{UNKNOWN_BALANCE_ACCOUNT}/balance",
        headers=headers(LOW_BALANCE_CLIENT),
    )
    assert available.json()["balance"] == "18.00"
    assert unavailable.status_code == 404
    assert unavailable.json()["error"]["code"] == "ACCOUNT_BALANCE_UNAVAILABLE"


async def test_authentication_and_invalid_input(
    client: AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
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
    headers: Callable[..., dict[str, str]],
) -> None:
    engine = create_async_engine(get_settings().database_url)
    try:
        sessions = async_sessionmaker(engine)
        async with sessions.begin() as session:
            assert list(
                await session.scalars(select(Client.id).order_by(Client.id))
            ) == [
                DEMO,
                LOW_BALANCE_CLIENT,
            ]
            for model, expected in (
                (Account, 26),
                (Counterparty, 24),
                (ClientCounterparty, 22),
                (Document, 48),
            ):
                assert (
                    await session.scalar(select(func.count()).select_from(model))
                    == expected
                )
            assert await session.scalar(select(func.count(Account.balance))) == 25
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


async def test_workspace_documents_follow_the_demo_session(
    client: AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    route = "/bubi/v1/documents"
    assert (await client.get(route)).status_code == 401
    all_ids = []
    for owner in (DEMO, LOW_BALANCE_CLIENT):
        auth = headers(owner)
        first = await client.get(route, params={"limit": 4}, headers=auth)
        second = await client.get(route, params={"limit": 4, "offset": 4}, headers=auth)
        bank = await client.get(
            f"/api/v1/clients/{owner}/documents", params={"limit": 4}, headers=auth
        )
        assert first.status_code == second.status_code == bank.status_code == 200
        assert first.json() == bank.json()
        first_ids = {row["id"] for row in first.json()}
        assert len(first_ids) == 4
        assert first_ids.isdisjoint(row["id"] for row in second.json())
        all_ids.append(first_ids)
    assert all_ids[0].isdisjoint(all_ids[1])
