from uuid import UUID

from fastapi import APIRouter, Request

from app.api.dependencies import Owner, Session
from app.bank_gateway import BankGateway
from app.conversation_schemas import DraftDecision, Message
from app.payment_decisions import decide

router = APIRouter(prefix="/bubi/v1/drafts", tags=["Payments"])


@router.post("/{id}/decision", response_model=Message)
async def decision(
    id: UUID,
    body: DraftDecision,
    session: Session,
    owner: Owner,
    request: Request,
) -> Message:
    gateway = BankGateway(
        request.app.state.bank_http, owner, request.headers.get("Authorization", "")
    )
    return await decide(session, gateway, owner, id, body)
