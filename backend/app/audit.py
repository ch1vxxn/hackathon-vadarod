import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import TraceEvent

request_id: ContextVar[UUID | None] = ContextVar("request_id", default=None)
current: ContextVar[tuple[AsyncSession, int, UUID, UUID] | None] = ContextVar(
    "audit_context",
    default=None,
)
logger = logging.getLogger("bubi.audit")


def configure_logging() -> None:
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    # Default access logs include concrete URLs with bank account numbers.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)


def log_http(method: str, route: str, outcome: str, status: int) -> None:
    logger.info(
        json.dumps(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "requestId": str(request_id.get()),
                "step": "http.request",
                "method": method,
                "route": route,
                "outcome": outcome,
                "httpStatus": status,
            }
        )
    )


@contextmanager
def capture(
    session: AsyncSession, owner: int, conversation: UUID, trace: UUID
) -> Iterator[None]:
    token = current.set((session, owner, conversation, trace))
    try:
        yield
    finally:
        current.reset(token)


def emit(
    step: str, outcome: str, *, call_id: UUID | None = None, **facts: JsonValue
) -> None:
    scope = current.get()
    if scope is not None:
        session, owner, conversation, trace = scope
        event(
            session, owner, conversation, trace, step, outcome, call_id=call_id, **facts
        )


def event(
    session: AsyncSession,
    owner: int,
    conversation: UUID,
    trace: UUID,
    step: str,
    outcome: str,
    /,
    *,
    call_id: UUID | None = None,
    **facts: JsonValue,
) -> None:
    stamp = datetime.now(UTC)
    correlation = call_id or request_id.get() or uuid4()
    session.add(
        TraceEvent(
            owner_id=owner,
            conversation_id=conversation,
            trace_id=trace,
            timestamp=stamp,
            request_id=correlation,
            step=step,
            outcome=outcome,
            facts=facts,
        )
    )
    logger.info(
        json.dumps(
            {
                "timestamp": stamp.isoformat(),
                "traceId": str(trace),
                "requestId": str(correlation),
                "step": step,
                "outcome": outcome,
                **{
                    key: facts[key]
                    for key in (
                        "draftId",
                        "draftVersion",
                        "documentId",
                        "actionId",
                        "channel",
                        "decision",
                        "httpStatus",
                        "resultCount",
                        "status",
                        "code",
                        "sourceIds",
                        "corpusVersion",
                    )
                    if key in facts
                },
            },
            ensure_ascii=False,
        )
    )
