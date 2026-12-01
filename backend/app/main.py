from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from http import HTTPStatus
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1.bank import router
from app.core import get_settings
from app.services import BankError


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if len(settings.bank_jwt_secret.get_secret_value().encode()) < 32:
        raise RuntimeError("BANK_JWT_SECRET должен содержать не менее 32 байт.")
    engine = create_async_engine(
        settings.database_url, pool_pre_ping=True, hide_parameters=True
    )
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="BUBI", lifespan=lifespan)
app.include_router(router)


@app.exception_handler(BankError)
async def bank_error(request: Request, error: BankError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else {}
    request_id = None
    try:
        request_id = str(UUID(request.headers.get("X-Request-ID", "")))
    except ValueError:
        pass
    if request_id is not None:
        headers["X-Request-ID"] = request_id
    payload = {"timestamp": datetime.now(UTC).isoformat()}
    if request.url.path.startswith("/api/v1/accounts/"):
        return JSONResponse(
            {
                **payload,
                "requestId": request_id,
                "error": {"code": error.code, "message": error.message},
            },
            status_code=error.status,
            headers=headers,
        )
    return JSONResponse(
        {
            **payload,
            "status": error.status,
            "error": HTTPStatus(error.status).phrase,
            "message": error.message,
            "path": request.url.path,
        },
        status_code=error.status,
        headers=headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    return await bank_error(
        request,
        BankError(
            400,
            "INVALID_REQUEST",
            "Проверьте параметры запроса и заголовок X-Request-ID.",
        ),
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, error: SQLAlchemyError) -> JSONResponse:
    status = 502 if request.url.path.startswith("/api/v1/accounts/") else 500
    return await bank_error(
        request,
        BankError(
            status,
            "BANK_UNAVAILABLE",
            "Данные симулятора временно недоступны. Повторите запрос.",
        ),
    )
