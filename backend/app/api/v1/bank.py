from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app import services
from app.core import Settings, get_settings
from app.schemas import (
    BalanceView,
    ClientProfile,
    CounterpartyView,
    DocumentFilters,
    DocumentView,
)
from app.services import BankError

router = APIRouter(prefix="/api/v1", tags=["Bank simulator"])


async def database(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


async def request_id(
    response: Response, value: Annotated[UUID, Header(alias="X-Request-ID")]
) -> None:
    response.headers["X-Request-ID"] = str(value)


async def bank_owner(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
    settings: Annotated[Settings, Depends(get_settings)],
) -> int:
    if credentials is not None:
        try:
            payload = jwt.decode(
                credentials.credentials,
                settings.bank_jwt_secret.get_secret_value(),
                algorithms=["HS256"],
                options={"require": ["sub", "exp"]},
            )
            owner_id = int(payload["sub"])
            if 0 < owner_id <= 2**63 - 1:
                return owner_id
        except (jwt.InvalidTokenError, ValueError):
            pass
    raise BankError(401, "UNAUTHORIZED", "Укажите действующий токен демо-сессии.")


Session = Annotated[AsyncSession, Depends(database)]
Owner = Annotated[int, Depends(bank_owner)]
ClientID = Annotated[int, Path(gt=0, le=2**63 - 1)]


@router.get(
    "/clients/{id}", response_model=ClientProfile, dependencies=[Depends(request_id)]
)
async def client(id: ClientID, session: Session, owner: Owner) -> ClientProfile:
    return await services.get_profile(session, id, owner)


@router.get(
    "/clients/{id}/counterparties",
    response_model=list[CounterpartyView],
    dependencies=[Depends(request_id)],
)
async def counterparties(
    id: ClientID,
    session: Session,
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
    session: Session,
    owner: Owner,
    filters: Annotated[DocumentFilters, Query()],
) -> list[DocumentView]:
    return await services.get_documents(session, id, owner, filters)


@router.get(
    "/accounts/{accountNumber}/balance",
    response_model=BalanceView,
    dependencies=[Depends(request_id)],
)
async def balance(accountNumber: str, session: Session, owner: Owner) -> BalanceView:
    return await services.get_balance(session, accountNumber, owner)
