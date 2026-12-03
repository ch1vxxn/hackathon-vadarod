import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ApiError
from app.models import Account, Client
from app.repositories import (
    accounts_for,
    counterparties_for,
    documents_for,
    recent_operations_for,
)
from app.schemas import (
    BalanceView,
    ClientProfile,
    CounterpartyView,
    Currency,
    DocumentFilters,
    DocumentView,
    FixtureClient,
    OperationView,
)

CURRENCIES = {"933": "BYN", "643": "RUB", "840": "USD", "978": "EUR"}


async def require_client(
    session: AsyncSession, client_id: int, owner_id: int
) -> Client:
    if client_id != owner_id:
        raise ApiError(403, "FORBIDDEN", "Клиент недоступен в этой демо-сессии.")
    client = await session.get(Client, client_id)
    if client is None:
        raise ApiError(404, "CLIENT_NOT_FOUND", "Клиент не найден.")
    return client


async def get_profile(
    session: AsyncSession, client_id: int, owner_id: int
) -> ClientProfile:
    client = await require_client(session, client_id, owner_id)
    fixture = FixtureClient.model_validate(client.profile)
    profile = ClientProfile.model_validate(client.profile)
    internal = (
        fixture.demo_disbursements.accounts if fixture.demo_disbursements else set()
    )
    profile.accounts = [
        iban
        for iban in dict.fromkeys(
            [*profile.accounts, *await accounts_for(session, client_id)]
        )
        if iban not in internal
    ]
    return profile


async def get_counterparties(
    session: AsyncSession,
    client_id: int,
    owner_id: int,
    unp: str | None,
    name: str | None,
) -> list[CounterpartyView]:
    await require_client(session, client_id, owner_id)
    needle = name.strip().casefold() if name else ""
    return [
        CounterpartyView.model_validate(item.profile)
        for item in await counterparties_for(session, client_id, unp)
        if needle in item.name.casefold()
    ]


async def get_documents(
    session: AsyncSession,
    client_id: int,
    owner_id: int,
    filters: DocumentFilters,
) -> list[DocumentView]:
    await require_client(session, client_id, owner_id)
    return [
        DocumentView.model_validate(item.payload)
        for item in await documents_for(session, client_id, filters)
    ]


async def get_recent_operations(
    session: AsyncSession, owner_id: int
) -> list[OperationView]:
    await require_client(session, owner_id, owner_id)
    operations = []
    for document in await recent_operations_for(session, owner_id, datetime.now(UTC)):
        executed_at = document.executed_at
        assert executed_at is not None
        view = DocumentView.model_validate(document.payload)
        fields = {item.enumName: item.value for item in view.attributes}
        operations.append(
            OperationView(
                documentId=document.id,
                executedAt=executed_at,
                amount=document.amount,
                currency=CURRENCIES.get(
                    fields.get("COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE") or ""
                ),
                recipientName=fields.get("COMMON_COLUMNS_CONTRAGENT"),
                purpose=fields.get("PAYMENT_PURPOSE"),
            )
        )
    return operations


async def get_balance(session: AsyncSession, iban: str, owner_id: int) -> BalanceView:
    if not re.fullmatch(r"BY[0-9]{2}[A-Z0-9]{24}", iban):
        raise ApiError(400, "INVALID_IBAN", "Укажите счёт в формате белорусского IBAN.")

    account = await session.get(Account, (owner_id, iban))
    if account is None:
        other = await session.scalar(
            select(Account.client_id).where(Account.iban == iban).limit(1)
        )
        if other is not None:
            raise ApiError(403, "FORBIDDEN", "Счёт недоступен в этой демо-сессии.")
        # The fixture pack contains known demo accounts with synthetic check digits.
        number = "".join(
            c if c.isdigit() else str(ord(c) - 55) for c in iban[4:] + iban[:4]
        )
        if int(number) % 97 != 1:
            raise ApiError(400, "INVALID_IBAN", "Проверьте контрольные цифры IBAN.")
        raise ApiError(404, "ACCOUNT_NOT_FOUND", "Счёт не найден.")

    if account.balance is None:
        raise ApiError(
            404,
            "ACCOUNT_BALANCE_UNAVAILABLE",
            "В демоданных нет остатка по этому счёту.",
        )
    return BalanceView(
        clientId=owner_id,
        accountNumber=iban,
        balance=account.balance,
        currency=Currency(
            code=account.currency_code, alphaCode=CURRENCIES[account.currency_code]
        ),
    )
