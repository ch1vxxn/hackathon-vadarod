from collections.abc import AsyncIterator
from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import Settings, get_settings
from app.errors import ApiError


async def database(request: Request) -> AsyncIterator[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = request.app.state.sessions
    async with factory() as session:
        yield session


async def bank_database(request: Request) -> AsyncIterator[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = request.app.state.bank_sessions
    async with factory() as session:
        yield session


async def demo_owner(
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
    raise ApiError(401, "UNAUTHORIZED", "Укажите действующий токен демо-сессии.")


Session = Annotated[AsyncSession, Depends(database)]
BankSession = Annotated[AsyncSession, Depends(bank_database)]
Owner = Annotated[int, Depends(demo_owner)]
