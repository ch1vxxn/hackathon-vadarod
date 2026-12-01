from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Response

from app import services
from app.api.dependencies import BankSession, Owner
from app.schemas import (
    BalanceView,
    ClientProfile,
    CounterpartyView,
    DocumentFilters,
    DocumentView,
)

router = APIRouter(prefix="/api/v1", tags=["Bank simulator"])


async def request_id(
    response: Response, value: Annotated[UUID, Header(alias="X-Request-ID")]
) -> None:
    response.headers["X-Request-ID"] = str(value)


ClientID = Annotated[int, Path(gt=0, le=2**63 - 1)]


@router.get(
    "/clients/{id}", response_model=ClientProfile, dependencies=[Depends(request_id)]
)
async def client(id: ClientID, session: BankSession, owner: Owner) -> ClientProfile:
    return await services.get_profile(session, id, owner)


@router.get(
    "/clients/{id}/counterparties",
    response_model=list[CounterpartyView],
    dependencies=[Depends(request_id)],
)
async def counterparties(
    id: ClientID,
    session: BankSession,
    owner: Owner,
    unp: Annotated[str | None, Query(pattern=r"^[0-9]{9}$")] = None,
    name: Annotated[str | None, Query(min_length=1)] = None,
) -> list[CounterpartyView]:
    return await services.get_counterparties(session, id, owner, unp, name)


@router.get(
    "/clients/{id}/documents",
    response_model=list[DocumentView],
    dependencies=[Depends(request_id)],
)
async def documents(
    id: ClientID,
    session: BankSession,
    owner: Owner,
    filters: Annotated[DocumentFilters, Query()],
) -> list[DocumentView]:
    return await services.get_documents(session, id, owner, filters)


@router.get(
    "/accounts/{accountNumber}/balance",
    response_model=BalanceView,
    dependencies=[Depends(request_id)],
)
async def balance(
    accountNumber: str, session: BankSession, owner: Owner
) -> BalanceView:
    return await services.get_balance(session, accountNumber, owner)
