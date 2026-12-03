from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Annotated
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import services
from app.api.dependencies import BankSession, Owner, Session
from app.api.v1.bank import router as bank_router
from app.api.v1.conversations import router as conversations_router
from app.api.v1.drafts import router as drafts_router
from app.api.v1.traces import router as traces_router
from app.audit import configure_logging, log_http
from app.audit import request_id as audit_request_id
from app.chat_model import ChatModel
from app.conversation_schemas import Message
from app.core import get_settings
from app.errors import ApiError
from app.local_chat import LocalChat
from app.schemas import DocumentFilters, DocumentView, OperationView


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    settings = get_settings()
    if len(settings.bank_jwt_secret.get_secret_value().encode()) < 32:
        raise RuntimeError("BANK_JWT_SECRET должен содержать не менее 32 байт.")
    engine = create_async_engine(
        settings.database_url, pool_pre_ping=True, hide_parameters=True
    )
    # Loopback bank requests need connections even while chat transactions hold locks.
    bank_engine = create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        pool_size=3,
        max_overflow=2,
    )
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.state.bank_sessions = async_sessionmaker(bank_engine, expire_on_commit=False)
    try:
        async with AsyncExitStack() as stack:
            app.state.bank_http = await stack.enter_async_context(
                httpx.AsyncClient(
                    base_url=settings.bank_base_url, timeout=5.0, trust_env=False
                )
            )
            chat: ChatModel | None = None
            if settings.bubi_chat_url:
                chat_http = await stack.enter_async_context(
                    httpx.AsyncClient(timeout=15.0, trust_env=False)
                )
                chat = LocalChat(
                    chat_http,
                    settings.bubi_chat_url,
                    settings.bubi_chat_model,
                    api_key=settings.bubi_chat_api_key.get_secret_value(),
                )
            app.state.chat_model = chat
            yield
    finally:
        await bank_engine.dispose()
        await engine.dispose()


app = FastAPI(title="BUBI", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        value.strip()
        for value in get_settings().bubi_web_origins.split(",")
        if value.strip()
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)
app.include_router(bank_router)
app.include_router(conversations_router)
app.include_router(drafts_router)
app.include_router(traces_router)


@app.get("/bubi/v1/documents", response_model=list[DocumentView])
async def documents(
    session: BankSession, owner: Owner, filters: Annotated[DocumentFilters, Query()]
) -> list[DocumentView]:
    return await services.get_documents(session, owner, owner, filters)


@app.get("/bubi/v1/operations", response_model=list[OperationView])
async def recent_operations(session: BankSession, owner: Owner) -> list[OperationView]:
    return await services.get_recent_operations(session, owner)


@app.get("/healthz")
async def health(request: Request, session: Session) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    connected = request.app.state.chat_model is not None
    status = {"status": "ok", "chatProvider": "local" if connected else "disabled"}
    if connected:
        status["chatModel"] = get_settings().bubi_chat_model
    return status


@app.middleware("http")
async def correlate(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    try:
        correlation = UUID(request.headers.get("X-Request-ID", ""))
    except ValueError:
        correlation = uuid4()
    token = audit_request_id.set(correlation)
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers.setdefault("X-Request-ID", str(correlation))
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "unmatched")
        log_http(request.method, route, "error" if status >= 400 else "ok", status)
        audit_request_id.reset(token)


@app.exception_handler(ApiError)
async def api_error(request: Request, error: ApiError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else {}
    if request.url.path.startswith("/bubi/v1/"):
        message = Message(
            messageId=uuid4(),
            traceId=error.trace_id or uuid4(),
            role="assistant",
            kind="error",
            text=error.message,
            data={"code": error.code, **error.data},
            actions=["explain"] if error.trace_id else [],
        )
        return JSONResponse(
            message.model_dump(mode="json"), status_code=error.status, headers=headers
        )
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
    if request.url.path.startswith("/bubi/v1/"):
        if any(item["type"] == "json_invalid" for item in error.errors()):
            return await api_error(
                request, ApiError(400, "INVALID_JSON", "Проверьте JSON запроса.")
            )
        return await api_error(
            request, ApiError(422, "INVALID_FIELD", "Проверьте поля запроса.")
        )
    return await api_error(
        request,
        ApiError(
            400,
            "INVALID_REQUEST",
            "Проверьте параметры запроса и заголовок X-Request-ID.",
        ),
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, error: SQLAlchemyError) -> JSONResponse:
    if request.url.path.startswith("/bubi/v1/"):
        return await api_error(
            request,
            ApiError(
                503,
                "CONVERSATION_UNAVAILABLE",
                "Диалог временно недоступен. Повторите запрос.",
            ),
        )
    status = 502 if request.url.path.startswith("/api/v1/accounts/") else 500
    return await api_error(
        request,
        ApiError(
            status,
            "BANK_UNAVAILABLE",
            "Данные симулятора временно недоступны. Повторите запрос.",
        ),
    )
