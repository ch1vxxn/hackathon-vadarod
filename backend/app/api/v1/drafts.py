from uuid import UUID

from fastapi import APIRouter, Request

from app.api.dependencies import Owner, Session
from app.bank_gateway import BankGateway
from app.conversation_schemas import DraftDecision, Message, SmsRequest
from app.payment_decisions import decide, lock_draft, require_pending
from app.payment_sms import SmsChallenge, issue_challenge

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


@router.post("/{id}/sms", response_model=SmsChallenge)
async def send_sms(
    id: UUID, body: SmsRequest, session: Session, owner: Owner
) -> SmsChallenge:
    async with session.begin():
        conversation, draft = await lock_draft(session, owner, id)
        await require_pending(session, conversation, draft, body.version)
        return await issue_challenge(session, draft)
